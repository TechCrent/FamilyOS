package expo.modules.familylink

import android.net.Uri
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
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
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * FamilyAI stage 3 (ADR 0005).
 * - Asks the family app's link service on this phone (C2): is it signed in, and a one-time link code.
 * - Keeps a key that only the fingerprint (or the phone's PIN) can use, to sign the server's one-time challenge
 *   when unlocking or confirming a Sensitive action (C7). The private half never leaves the phone's keystore.
 */
class FamilyLinkModule : Module() {
  private val authority = Uri.parse("content://com.familyos.app.familyai-link")
  private val alias = "familyai_unlock"

  override fun definition() = ModuleDefinition {
    Name("FamilyLink")

    // {installed, signed_in, error?}. Runs off the main thread: "code" goes to the server.
    AsyncFunction("ask") { method: String ->
      if (method != "status" && method != "code") throw CodedException("ERR_METHOD", "Unknown question.", null)
      val context = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)
      val out = mutableMapOf<String, Any?>("installed" to true, "signed_in" to false)
      try {
        val bundle = context.contentResolver.call(authority, method, null, null)
        if (bundle == null) {
          out["installed"] = false
        } else {
          out["signed_in"] = bundle.getBoolean("signed_in", false)
          bundle.getString("error")?.let { out["error"] = it }
          bundle.getString("code")?.let { out["code"] = it }
          bundle.getString("device_id")?.let { out["device_id"] = it }
          bundle.getString("api_base")?.let { out["api_base"] = it }
        }
      } catch (e: IllegalArgumentException) {
        out["installed"] = false // no such provider: the family app isn't installed
      } catch (e: SecurityException) {
        out["error"] = "not_allowed" // installed, but not signed with our key
      }
      out
    }

    // Whether this phone's lock (fingerprint, face, or PIN/pattern on Android 11+) can unlock the key. Not every
    // phone has a fingerprint, or any screen lock: then FamilyAI uses the person's password instead.
    Function("canUseLock") {
      val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
      lockUsable() && ks.containsAlias(alias)
    }

    // The public half of the phone-lock key ("p256:<SubjectPublicKeyInfo, base64url>"), made on first use; "" when
    // the phone's lock can't be used (no key is made).
    AsyncFunction("unlockKey") {
      val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
      if (!lockUsable()) {
        if (ks.containsAlias(alias)) ks.deleteEntry(alias)
        return@AsyncFunction ""
      }
      if (!ks.containsAlias(alias)) makeKey()
      val der = ks.getCertificate(alias).publicKey.encoded
      "p256:" + Base64.encodeToString(der, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)
    }

    AsyncFunction("deleteUnlockKey") {
      val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
      if (ks.containsAlias(alias)) ks.deleteEntry(alias)
    }

    // Shows the phone's fingerprint (or PIN) prompt, with what is being agreed to, then signs `message` with the key. Base64url DER signature.
    AsyncFunction("sign") { message: String, title: String, details: String, promise: Promise ->
      val activity = appContext.currentActivity as? FragmentActivity
        ?: return@AsyncFunction promise.reject(CodedException("ERR_NO_ACTIVITY", "Open the app and try again.", null))
      val signature: Signature
      try {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val key = ks.getKey(alias, null) as? PrivateKey
          ?: return@AsyncFunction promise.reject(CodedException("ERR_NO_KEY", "Link FamilyAI again.", null))
        signature = Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
      } catch (e: KeyPermanentlyInvalidatedException) {
        // A fingerprint was added or removed: the key no longer works, by design. Linking again makes a new one.
        return@AsyncFunction promise.reject(CodedException("ERR_KEY_INVALID", "Link FamilyAI again.", e))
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
            promise.reject(CodedException("ERR_SIGN", "That didn't work. Try again.", e))
          }
        }

        override fun onAuthenticationError(code: Int, text: CharSequence) {
          val cancelled = code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON ||
            code == BiometricPrompt.ERROR_CANCELED
          promise.reject(CodedException(if (cancelled) "ERR_CANCELLED" else "ERR_BIOMETRIC", text.toString(), null))
        }
      }
      BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), callback)
        .authenticate(info, BiometricPrompt.CryptoObject(signature))
    }.runOnQueue(Queues.MAIN)
  }

  private val authenticators get() =
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) BIOMETRIC_STRONG or DEVICE_CREDENTIAL else BIOMETRIC_STRONG

  private fun lockUsable(): Boolean {
    val context = appContext.reactContext ?: return false
    return BiometricManager.from(context).canAuthenticate(authenticators) == BiometricManager.BIOMETRIC_SUCCESS
  }

  private fun makeKey() {
    val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
      .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
      .setDigests(KeyProperties.DIGEST_SHA256)
      .setUserAuthenticationRequired(true)
      .apply {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
          setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
        }
      }
      .build()
    KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply { initialize(spec) }.generateKeyPair()
  }
}
