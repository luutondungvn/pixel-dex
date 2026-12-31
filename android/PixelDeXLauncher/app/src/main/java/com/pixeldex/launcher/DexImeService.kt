package com.pixeldex.launcher

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.inputmethodservice.InputMethodService
import android.util.Log
import android.view.KeyEvent
import android.view.inputmethod.EditorInfo

/**
 * Independent hardware-keyboard InputMethodService for Pixel DeX virtual displays.
 *
 * Operates completely independently of the PC's system IME (EVKey / UniKey / Windows IME):
 * - EN mode: clean ASCII pass-through.
 * - VI mode: built-in Vietnamese Telex Unicode (NFC, Gboard/Gapps standard).
 * - Ctrl+Space toggles EN <-> VI globally.
 * - Zero soft keyboard popup on desktop virtual displays.
 */
class DexImeService : InputMethodService() {

    private val telex = TelexEngine()
    private val consumedKeyCodes = HashSet<Int>()
    private lateinit var prefs: PrefsStore

    private val modeReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_IME_MODE_CHANGED) return
            commitAndClear()
            val mode = intent.getStringExtra("mode")
            if (!mode.isNullOrBlank()) {
                prefs.imeMode = mode
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        prefs = PrefsStore(this)
        val failures = TelexEngine.selfTest()
        if (failures.isNotEmpty()) {
            Log.w(TAG, "Telex selfTest failures: $failures")
        } else {
            Log.i(TAG, "Telex selfTest PASS (20/20)")
        }
        try {
            registerReceiver(
                modeReceiver,
                IntentFilter(DexBridge.ACTION_IME_MODE_CHANGED),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {
        }
    }

    override fun onDestroy() {
        try {
            unregisterReceiver(modeReceiver)
        } catch (_: Throwable) {
        }
        super.onDestroy()
    }

    override fun onEvaluateInputViewShown(): Boolean = false

    override fun onEvaluateFullscreenMode(): Boolean = false

    override fun onStartInput(attribute: EditorInfo?, restarting: Boolean) {
        super.onStartInput(attribute, restarting)
        telex.clear()
        consumedKeyCodes.clear()
    }

    override fun onFinishInput() {
        super.onFinishInput()
        telex.clear()
        consumedKeyCodes.clear()
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        super.onFinishInputView(finishingInput)
        telex.clear()
    }

    override fun onUpdateSelection(
        oldSelStart: Int,
        oldSelEnd: Int,
        newSelStart: Int,
        newSelEnd: Int,
        candidatesStart: Int,
        candidatesEnd: Int
    ) {
        super.onUpdateSelection(
            oldSelStart,
            oldSelEnd,
            newSelStart,
            newSelEnd,
            candidatesStart,
            candidatesEnd
        )
        if (telex.hasContent() &&
            (candidatesStart < 0 || newSelStart < candidatesStart || newSelStart > candidatesEnd)
        ) {
            telex.clear()
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        // Global shortcut: Ctrl+Space toggles EN <-> VI
        if (event.isCtrlPressed && keyCode == KeyEvent.KEYCODE_SPACE) {
            commitAndClear()
            val next = if (prefs.imeMode == PrefsStore.IME_VI) PrefsStore.IME_EN else PrefsStore.IME_VI
            prefs.imeMode = next
            sendBroadcast(
                Intent(DexBridge.ACTION_IME_MODE_CHANGED)
                    .setPackage(packageName)
                    .putExtra("mode", next)
            )
            consumedKeyCodes.add(keyCode)
            return true
        }

        if (event.isCtrlPressed || event.isAltPressed || event.isMetaPressed) {
            commitAndClear()
            return super.onKeyDown(keyCode, event)
        }

        // EN mode: pure pass-through
        if (prefs.imeMode != PrefsStore.IME_VI) {
            commitAndClear()
            return super.onKeyDown(keyCode, event)
        }

        // VI Telex mode
        if (keyCode in KeyEvent.KEYCODE_A..KeyEvent.KEYCODE_Z) {
            val base = 'a' + (keyCode - KeyEvent.KEYCODE_A)
            val upper = event.isShiftPressed xor event.isCapsLockOn
            val ch = if (upper) base.uppercaseChar() else base
            val updated = telex.processChar(ch)
            currentInputConnection?.setComposingText(updated, 1)
            consumedKeyCodes.add(keyCode)
            return true
        }

        if (keyCode == KeyEvent.KEYCODE_DEL && telex.hasContent()) {
            val updated = telex.backspace()
            currentInputConnection?.setComposingText(updated.orEmpty(), 1)
            consumedKeyCodes.add(keyCode)
            return true
        }

        // Keep composing word across modifier-only presses (e.g. Shift mid-word)
        if (keyCode in MODIFIER_KEYS) {
            return super.onKeyDown(keyCode, event)
        }

        // Any other key (Space, Enter, punctuation, arrows, etc.) commits the word and passes through
        commitAndClear()
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (consumedKeyCodes.remove(keyCode)) return true
        return super.onKeyUp(keyCode, event)
    }

    private fun commitAndClear() {
        if (telex.hasContent()) {
            currentInputConnection?.finishComposingText()
            telex.clear()
        }
    }

    companion object {
        private const val TAG = "DexImeService"
        private val MODIFIER_KEYS = setOf(
            KeyEvent.KEYCODE_SHIFT_LEFT,
            KeyEvent.KEYCODE_SHIFT_RIGHT,
            KeyEvent.KEYCODE_CAPS_LOCK,
            KeyEvent.KEYCODE_ALT_LEFT,
            KeyEvent.KEYCODE_ALT_RIGHT,
            KeyEvent.KEYCODE_CTRL_LEFT,
            KeyEvent.KEYCODE_CTRL_RIGHT,
            KeyEvent.KEYCODE_META_LEFT,
            KeyEvent.KEYCODE_META_RIGHT
        )
    }
}
