package expo.modules.vaultlock

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import expo.modules.kotlin.Promise
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec

/**
 * Opens the vault with the phone's own lock: fingerprint, a strong face unlock, PIN, pattern or password (ADR 0002 D2).
 * One AES-256 key per person, made in the phone's secure hardware, never exportable, and usable only after the lock is
 * passed, for every single use. It seals the vault's device key; the sealed text is kept by the app and is useless
 * without this key. Before Android 11 a key can't be tied to a PIN, so only a fingerprint or face works there.
 * Errors: ERR_CANCELLED, ERR_LOCKED_OUT, ERR_KEY_INVALID, ERR_NO_KEY, ERR_NO_LOCK, ERR_SOFTWARE_KEY, ERR_NO_ACTIVITY, ERR_LOCK.
 */
class VaultLockModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("VaultLock")

    Function("canUseLock") { lockUsable() }

    Function("hasKey") { alias: String -> keyStore().containsAlias(alias) }

    AsyncFunction("deleteKey") { alias: String -> drop(alias) }

    // Makes a new key under that name, shows the phone's prompt and seals `text`: "iv.data", base64url.
    AsyncFunction("seal") { alias: String, text: String, title: String, promise: Promise ->
      try {
        if (!lockUsable()) throw CodedException("ERR_NO_LOCK", "This phone has no lock to use.", null)
        makeKey(alias)
        val cipher = Cipher.getInstance(TRANSFORM).apply { init(Cipher.ENCRYPT_MODE, key(alias)) }
        ask(cipher, title, promise) { c ->
          val data = c.doFinal(text.toByteArray(Charsets.UTF_8))
          "${b64(c.iv)}.${b64(data)}"
        }
      } catch (e: Exception) {
        reject(promise, e)
      }
    }.runOnQueue(Queues.MAIN)

    // Shows the phone's prompt and opens what `seal` made.
    AsyncFunction("open") { alias: String, sealed: String, title: String, promise: Promise ->
      try {
        val parts = sealed.split(".")
        if (parts.size != 2) throw CodedException("ERR_NO_KEY", "Nothing is saved on this phone.", null)
        val cipher = Cipher.getInstance(TRANSFORM)
          .apply { init(Cipher.DECRYPT_MODE, key(alias), GCMParameterSpec(128, unb64(parts[0]))) }
        ask(cipher, title, promise) { c -> String(c.doFinal(unb64(parts[1])), Charsets.UTF_8) }
      } catch (e: Exception) {
        reject(promise, e)
      }
    }.runOnQueue(Queues.MAIN)
  }

  private fun reject(promise: Promise, e: Exception) = promise.reject(
    when (e) {
      is CodedException -> e
      is KeyPermanentlyInvalidatedException -> CodedException("ERR_KEY_INVALID", "The phone's lock changed.", e)
      else -> CodedException("ERR_LOCK", "The phone's lock didn't work.", e)
    },
  )

  private fun ask(cipher: Cipher, title: String, promise: Promise, use: (Cipher) -> String) {
    val activity = appContext.currentActivity as? FragmentActivity
      ?: throw CodedException("ERR_NO_ACTIVITY", "Open the app and try again.", null)
    val info = BiometricPrompt.PromptInfo.Builder().setTitle(title).setAllowedAuthenticators(authenticators).apply {
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) setNegativeButtonText("Use passphrase")
    }.build()
    val callback = object : BiometricPrompt.AuthenticationCallback() {
      override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
        try {
          promise.resolve(use(result.cryptoObject?.cipher ?: throw IllegalStateException("no cipher")))
        } catch (e: Exception) {
          reject(promise, e)
        }
      }

      override fun onAuthenticationError(code: Int, text: CharSequence) {
        val name = when (code) {
          BiometricPrompt.ERROR_USER_CANCELED, BiometricPrompt.ERROR_NEGATIVE_BUTTON, BiometricPrompt.ERROR_CANCELED -> "ERR_CANCELLED"
          BiometricPrompt.ERROR_LOCKOUT, BiometricPrompt.ERROR_LOCKOUT_PERMANENT -> "ERR_LOCKED_OUT"
          else -> "ERR_LOCK"
        }
        promise.reject(CodedException(name, text.toString(), null))
      }
    }
    BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), callback)
      .authenticate(info, BiometricPrompt.CryptoObject(cipher))
  }

  private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

  private fun key(alias: String): SecretKey = keyStore().getKey(alias, null) as? SecretKey
    ?: throw CodedException("ERR_NO_KEY", "Nothing is saved on this phone.", null)

  private fun drop(alias: String) {
    val ks = keyStore()
    if (ks.containsAlias(alias)) ks.deleteEntry(alias)
  }

  private val authenticators get() =
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) BIOMETRIC_STRONG or DEVICE_CREDENTIAL else BIOMETRIC_STRONG

  private fun lockUsable(): Boolean {
    val context = appContext.reactContext ?: return false
    return BiometricManager.from(context).canAuthenticate(authenticators) == BiometricManager.BIOMETRIC_SUCCESS
  }

  /** StrongBox first (Android 9+), the phone's other secure hardware after. Never a key kept in software. */
  private fun makeKey(alias: String) {
    drop(alias)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
      try {
        return generate(alias, strongBox = true)
      } catch (e: Exception) {
        drop(alias) // no StrongBox on this phone
      }
    }
    generate(alias, strongBox = false)
    if (!insideHardware(key(alias))) {
      drop(alias)
      throw CodedException("ERR_SOFTWARE_KEY", "This phone can't keep the key safe.", null)
    }
  }

  private fun generate(alias: String, strongBox: Boolean) {
    val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
      .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
      .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
      .setKeySize(256)
      .setUserAuthenticationRequired(true) // every use, not a time window
      .apply {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
          setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
        }
        if (strongBox && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) setIsStrongBoxBacked(true)
      }
      .build()
    KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply { init(spec) }.generateKey()
  }

  @Suppress("DEPRECATION")
  private fun insideHardware(key: SecretKey): Boolean = try {
    val info = SecretKeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java) as KeyInfo
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) info.securityLevel != KeyProperties.SECURITY_LEVEL_SOFTWARE
    else info.isInsideSecureHardware
  } catch (e: Exception) {
    false
  }

  private fun b64(bytes: ByteArray): String = Base64.encodeToString(bytes, FLAGS)
  private fun unb64(text: String): ByteArray = Base64.decode(text, FLAGS)

  private companion object {
    const val TRANSFORM = "AES/GCM/NoPadding"
    const val FLAGS = Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP
  }
}
