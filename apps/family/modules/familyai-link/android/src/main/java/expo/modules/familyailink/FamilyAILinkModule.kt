package expo.modules.familyailink

import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** The family app's JavaScript sets the link secret after sign-in and clears it on sign-out. */
class FamilyAILinkModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("FamilyAILink")

    Function("setLink") { apiBase: String, secret: String, deviceId: String, account: String ->
      val context = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)
      LinkStore.prefs(context).edit()
        .putString(LinkStore.API_BASE, apiBase.trimEnd('/'))
        .putString(LinkStore.SECRET, secret)
        .putString(LinkStore.DEVICE_ID, deviceId)
        .putString(LinkStore.ACCOUNT, account)
        .commit()
    }

    Function("clearLink") {
      appContext.reactContext?.let { LinkStore.clear(it) }
    }

    // A secret the server refused is forgotten (LinkProvider), so one that is still here works.
    Function("hasLinkFor") { apiBase: String, account: String ->
      val context = appContext.reactContext ?: return@Function false
      val prefs = LinkStore.prefs(context)
      !prefs.getString(LinkStore.SECRET, null).isNullOrEmpty() && account.isNotEmpty() &&
        prefs.getString(LinkStore.ACCOUNT, null) == account &&
        prefs.getString(LinkStore.API_BASE, null) == apiBase.trimEnd('/')
    }
  }
}
