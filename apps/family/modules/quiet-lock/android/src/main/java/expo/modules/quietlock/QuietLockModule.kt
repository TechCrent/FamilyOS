package expo.modules.quietlock

import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** Nothing to call from the app: it is here so that QuietLockService is built in. */
class QuietLockModule : Module() {
  override fun definition() = ModuleDefinition { Name("QuietLock") }
}
