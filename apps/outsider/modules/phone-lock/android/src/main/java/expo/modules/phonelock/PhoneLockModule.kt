package expo.modules.phonelock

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
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * Sign in and unlock with the phone's own lock.
 * One P-256 key per person on this phone, made in the secure hardware (StrongBox when the phone has it), usable only
 * after the phone's lock is passed for each single use, and never exportable. The server keeps the public half.
 * The key is ended for good when the phone's lock changes in a way that matters (a fingerprint or face is added, or
 * the screen lock is removed): signing then fails with ERR_KEY_INVALID and the app asks for the password.
 */
class PhoneLockModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("PhoneLock")

    // Whether this phone has a lock the key can be tied to. Before Android 11 only a fingerprint or face can be tied to
    // a key (a PIN, pattern or password can't be), so a phone with only a PIN says no there.
    Function("canUseLock") { lockUsable() }

    Function("hasKey") { alias: String -> keyStore().containsAlias(alias) }

    // Makes the key (replacing any under that name) and returns its public half and where it lives:
    // { publicKey: "p256:<SubjectPublicKeyInfo, base64url>", protection: "strongbox" | "hardware" }.
    // Refuses to make a key that isn't in secure hardware.
    AsyncFunction("createKey") { alias: String ->
      if (!lockUsable()) throw CodedException("ERR_NO_LOCK", "This phone has no lock to use.", null)
      val ks = keyStore()
      if (ks.containsAlias(alias)) ks.deleteEntry(alias)
      val strongbox = makeKey(alias)
      val pair = ks.getCertificate(alias).publicKey
      val private = ks.getKey(alias, null) as PrivateKey
      if (!insideHardware(private)) {
        ks.deleteEntry(alias)
        throw CodedException("ERR_SOFTWARE_KEY", "This phone can't keep the key safe.", null)
      }
      mapOf(
        "publicKey" to "p256:" + Base64.encodeToString(pair.encoded, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP),
        "protection" to if (strongbox) "strongbox" else "hardware",
      )
    }

    AsyncFunction("deleteKey") { alias: String ->
      val ks = keyStore()
      if (ks.containsAlias(alias)) ks.deleteEntry(alias)
    }

    // Shows the phone's lock prompt with the title and detail, then signs `message` with the key: base64url DER.
    // Errors: ERR_CANCELLED (backed out), ERR_LOCKED_OUT (too many wrong tries), ERR_KEY_INVALID (the key is gone),
    // ERR_NO_KEY, ERR_BIOMETRIC (anything else).
    AsyncFunction("sign") { alias: String, message: String, title: String, details: String, promise: Promise ->
      val activity = appContext.currentActivity as? FragmentActivity
        ?: return@AsyncFunction promise.reject(CodedException("ERR_NO_ACTIVITY", "Open the app and try again.", null))
      val signature: Signature
      try {
        val key = keyStore().getKey(alias, null) as? PrivateKey
          ?: return@AsyncFunction promise.reject(CodedException("ERR_NO_KEY", "Use your password.", null))
        signature = Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
      } catch (e: KeyPermanentlyInvalidatedException) {
        return@AsyncFunction promise.reject(CodedException("ERR_KEY_INVALID", "Use your password.", e))
      } catch (e: Exception) {
        return@AsyncFunction promise.reject(CodedException("ERR_NO_KEY", "Use your password.", e))
      }
      val modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
      val info = BiometricPrompt.PromptInfo.Builder().setTitle(title).apply {
        if (details.isNotEmpty()) setDescription(details)
        if (modern) setAllowedAuthenticators(BIOMETRIC_STRONG or DEVICE_CREDENTIAL)
        else { setAllowedAuthenticators(BIOMETRIC_STRONG); setNegativeButtonText("Use password") }
      }.build()
      val callback = object : BiometricPrompt.AuthenticationCallback() {
        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
          try {
            val s = result.cryptoObject?.signature ?: throw IllegalStateException("no signature")
            s.update(message.toByteArray(Charsets.UTF_8))
            promise.resolve(Base64.encodeToString(s.sign(), Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP))
          } catch (e: Exception) {
            promise.reject(CodedException("ERR_BIOMETRIC", "That didn't work. Try again.", e))
          }
        }

        override fun onAuthenticationError(code: Int, text: CharSequence) {
          val cancelled = code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON ||
            code == BiometricPrompt.ERROR_CANCELED
          val lockedOut = code == BiometricPrompt.ERROR_LOCKOUT || code == BiometricPrompt.ERROR_LOCKOUT_PERMANENT
          promise.reject(CodedException(if (cancelled) "ERR_CANCELLED" else if (lockedOut) "ERR_LOCKED_OUT" else "ERR_BIOMETRIC", text.toString(), null))
        }
      }
      BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), callback)
        .authenticate(info, BiometricPrompt.CryptoObject(signature))
    }.runOnQueue(Queues.MAIN)
  }

  private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

  private val authenticators get() =
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) BIOMETRIC_STRONG or DEVICE_CREDENTIAL else BIOMETRIC_STRONG

  private fun lockUsable(): Boolean {
    val context = appContext.reactContext ?: return false
    return BiometricManager.from(context).canAuthenticate(authenticators) == BiometricManager.BIOMETRIC_SUCCESS
  }

  /** Makes the key; true when it is in StrongBox. StrongBox first (Android 9+), the phone's other secure hardware after. */
  private fun makeKey(alias: String): Boolean {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
      try {
        generate(alias, strongBox = true)
        return true
      } catch (e: Exception) {
        // No StrongBox on this phone (or it can't do this): the trusted environment is the next best.
        val ks = keyStore()
        if (ks.containsAlias(alias)) ks.deleteEntry(alias)
      }
    }
    generate(alias, strongBox = false)
    return false
  }

  private fun generate(alias: String, strongBox: Boolean) {
    val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
      .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
      .setDigests(KeyProperties.DIGEST_SHA256)
      .setUserAuthenticationRequired(true) // every use, not a time window
      .apply {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
          setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
        }
        if (strongBox && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) setIsStrongBoxBacked(true)
      }
      .build()
    KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply { initialize(spec) }.generateKeyPair()
  }

  @Suppress("DEPRECATION")
  private fun insideHardware(key: PrivateKey): Boolean = try {
    val info = KeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) info.securityLevel != KeyProperties.SECURITY_LEVEL_SOFTWARE
    else info.isInsideSecureHardware
  } catch (e: Exception) {
    false
  }
}
