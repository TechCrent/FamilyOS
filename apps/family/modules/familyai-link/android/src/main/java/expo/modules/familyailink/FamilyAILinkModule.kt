package expo.modules.familyailink

import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** The family app's JavaScript sets the link secret after sign-in and clears it on sign-out. */
class FamilyAILinkModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("FamilyAILink")

    Function("setLink") { apiBase: String, secret: String, deviceId: String ->
      val context = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)
      LinkStore.prefs(context).edit()
        .putString(LinkStore.API_BASE, apiBase.trimEnd('/'))
        .putString(LinkStore.SECRET, secret)
        .putString(LinkStore.DEVICE_ID, deviceId)
        .commit()
    }

    Function("clearLink") {
      appContext.reactContext?.let { LinkStore.clear(it) }
    }

    Function("hasLink") {
      val context = appContext.reactContext ?: return@Function false
      !LinkStore.prefs(context).getString(LinkStore.SECRET, null).isNullOrEmpty()
    }
  }
}
