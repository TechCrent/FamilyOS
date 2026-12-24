package expo.modules.familyailink

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKeys

/** Where the family app keeps what its link service needs: encrypted with a key in the phone's keystore. */
object LinkStore {
  private const val FILE = "familyai_link"
  const val API_BASE = "api_base"
  const val SECRET = "secret"
  const val DEVICE_ID = "device_id"

  fun prefs(context: Context): SharedPreferences {
    val master = MasterKeys.getOrCreate(MasterKeys.AES256_GCM_SPEC)
    return EncryptedSharedPreferences.create(
      FILE, master, context.applicationContext,
      EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
      EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )
  }

  fun clear(context: Context) {
    prefs(context).edit().clear().commit()
  }
}
