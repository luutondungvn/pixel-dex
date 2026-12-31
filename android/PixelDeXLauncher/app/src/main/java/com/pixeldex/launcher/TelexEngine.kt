package com.pixeldex.launcher

/**
 * Pure Kotlin Vietnamese Telex Unicode (NFC precomposed) input engine matching
 * Gboard / Google Vietnamese Telex behavior.
 *
 * Works completely independently of the PC's system input method (EVKey/UniKey).
 */
class TelexEngine {

    private data class Slot(
        var base: Char,       // lowercase base vowel/consonant: a,e,i,o,u,y,d,...
        var upper: Boolean,   // original case
        var mod: Int = 0,     // 0=none, 1=circumflex(â/ê/ô), 2=breve(ă), 3=horn(ơ/ư), 4=stroke(đ)
        var tone: Int = 0     // 0=none, 1=sắc, 2=huyền, 3=hỏi, 4=ngã, 5=nặng
    )

    private val slots = ArrayList<Slot>()
    private var lastUndoKey: Char? = null

    fun hasContent(): Boolean = slots.isNotEmpty()

    fun currentWord(): String = render()

    fun clear() {
        slots.clear()
        lastUndoKey = null
    }

    fun backspace(): String? {
        if (slots.isEmpty()) return null
        slots.removeAt(slots.size - 1)
        lastUndoKey = null
        return render()
    }

    fun processChar(ch: Char): String {
        val low = ch.lowercaseChar()
        val isUp = ch.isUpperCase()

        if (low !in 'a'..'z') {
            clear()
            return ch.toString()
        }

        // If user just undid a modifier/tone via double-key, treat next char literally.
        if (lastUndoKey == low) {
            lastUndoKey = null
            slots.add(Slot(low, isUp))
            return render()
        }
        lastUndoKey = null

        // 1. Tone keys: s, f, r, x, j, z
        val toneVal = TONE_KEYS[low]
        if (toneVal != null) {
            if (tryApplyTone(toneVal, low, isUp)) return render()
            slots.add(Slot(low, isUp))
            return render()
        }

        // 2. dd -> đ (and ddd -> dd)
        if (low == 'd' && slots.isNotEmpty()) {
            val prev = slots.last()
            if (prev.base == 'd') {
                if (prev.mod == 4) {
                    prev.mod = 0
                    slots.add(Slot('d', isUp))
                    lastUndoKey = 'd'
                    return render()
                }
                prev.mod = 4
                return render()
            }
        }

        // 3. Circumflex double-vowel modifiers: aa->â, ee->ê, oo->ô
        if (low == 'a' || low == 'e' || low == 'o') {
            val idx = findLastVowelForMod(low)
            if (idx >= 0) {
                val target = slots[idx]
                if (target.mod == 1) {
                    // Undo: aaa -> aa, eee -> ee, ooo -> oo
                    target.mod = 0
                    slots.add(Slot(low, isUp))
                    lastUndoKey = low
                    repositionTone()
                    return render()
                }
                if (target.mod == 0) {
                    target.mod = 1
                    repositionTone()
                    return render()
                }
            }
        }

        // 4. Horn/breve modifier: w (aw->ă, ow->ơ, uw->ư, uow->ươ, standalone/post-consonant w->ư)
        if (low == 'w') {
            if (tryApplyW(isUp)) return render()
            // Standalone / post-consonant w -> ư (Gboard/Unikey Telex standard)
            slots.add(Slot('u', isUp, mod = 3))
            repositionTone()
            return render()
        }

        // 5. Regular letter
        slots.add(Slot(low, isUp))
        repositionTone()
        return render()
    }

    private fun tryApplyW(isUp: Boolean): Boolean {
        if (slots.isEmpty()) return false
        val last = slots.last()

        // Undo if previous vowel already has breve/horn (aww->aw, oww->ow, uww->uw)
        val hornIdx = findLastHornOrBreveIndex()
        if (hornIdx >= 0 && last.base !in VOWELS && slots.none { it.base in VOWELS && it.mod == 0 }) {
            // Only undo when immediately pressing w again on the modified vowel
            if (hornIdx == slots.size - 1) {
                slots[hornIdx].mod = 0
                slots.add(Slot('w', isUp))
                lastUndoKey = 'w'
                repositionTone()
                return true
            }
        }

        // Check compound uo / uơ -> ươ (e.g. duoc -> được, nguoisw -> người, huowngs -> hướng)
        for (i in slots.size - 2 downTo 0) {
            val s0 = slots[i]
            val s1 = slots[i + 1]
            if (s0.base == 'u' && s1.base == 'o' && !(i > 0 && slots[i - 1].base == 'q')) {
                if (s0.mod == 3 && s1.mod == 3) {
                    // Undo uơw -> uow
                    s0.mod = 0
                    s1.mod = 0
                    slots.add(Slot('w', isUp))
                    lastUndoKey = 'w'
                    repositionTone()
                    return true
                }
                if (s0.mod == 0 && (s1.mod == 0 || s1.mod == 3)) {
                    s0.mod = 3
                    s1.mod = 3
                    repositionTone()
                    return true
                }
            }
        }

        // Last vowel in current syllable cluster
        for (i in slots.size - 1 downTo 0) {
            val s = slots[i]
            when (s.base) {
                'a' -> {
                    if (s.mod == 2) {
                        s.mod = 0
                        slots.add(Slot('w', isUp))
                        lastUndoKey = 'w'
                    } else if (s.mod == 0) {
                        s.mod = 2
                    } else {
                        continue
                    }
                    repositionTone()
                    return true
                }
                'o' -> {
                    if (s.mod == 3) {
                        s.mod = 0
                        slots.add(Slot('w', isUp))
                        lastUndoKey = 'w'
                    } else if (s.mod == 0) {
                        s.mod = 3
                    } else {
                        continue
                    }
                    repositionTone()
                    return true
                }
                'u' -> {
                    if (i > 0 && slots[i - 1].base == 'q') continue
                    if (s.mod == 3) {
                        s.mod = 0
                        slots.add(Slot('w', isUp))
                        lastUndoKey = 'w'
                    } else if (s.mod == 0) {
                        s.mod = 3
                    } else {
                        continue
                    }
                    repositionTone()
                    return true
                }
            }
        }
        return false
    }

    private fun tryApplyTone(toneVal: Int, key: Char, isUp: Boolean): Boolean {
        val vowelIndices = syllableVowelIndices()
        if (vowelIndices.isEmpty()) return false

        val existingTone = slots.firstOrNull { it.tone != 0 }?.tone ?: 0
        if (toneVal == 0) {
            // 'z' removes existing tone; otherwise literal 'z'
            if (existingTone == 0) return false
            clearTones()
            return true
        }

        if (existingTone == toneVal) {
            // Double tone key removes tone and appends literal key (ass->as, aff->af...)
            clearTones()
            slots.add(Slot(key, isUp))
            lastUndoKey = key
            return true
        }

        val targetIdx = chooseToneVowelIndex(vowelIndices) ?: return false
        clearTones()
        slots[targetIdx].tone = toneVal
        return true
    }

    private fun findLastVowelForMod(vowel: Char): Int {
        for (i in slots.size - 1 downTo 0) {
            if (slots[i].base == vowel) {
                if (vowel == 'o' && i > 0 && slots[i - 1].base == 'u' && slots[i - 1].mod == 3) {
                    continue
                }
                return i
            }
        }
        return -1
    }

    private fun findLastHornOrBreveIndex(): Int {
        for (i in slots.size - 1 downTo 0) {
            if (slots[i].mod == 2 || slots[i].mod == 3) return i
        }
        return -1
    }

    private fun clearTones() {
        for (s in slots) s.tone = 0
    }

    private fun repositionTone() {
        val existingTone = slots.firstOrNull { it.tone != 0 }?.tone ?: return
        val vowelIndices = syllableVowelIndices()
        val targetIdx = chooseToneVowelIndex(vowelIndices) ?: return
        clearTones()
        slots[targetIdx].tone = existingTone
    }

    /** Returns indices of vowels participating in the main vowel cluster (excluding 'qu'/'gi' glides). */
    private fun syllableVowelIndices(): List<Int> {
        val all = ArrayList<Int>()
        for (i in slots.indices) {
            if (slots[i].base in VOWELS) all.add(i)
        }
        if (all.size <= 1) return all

        // Ignore 'u' in leading 'qu' when another vowel follows
        val first = all[0]
        if (slots[first].base == 'u' && first > 0 && slots[first - 1].base == 'q') {
            all.removeAt(0)
        }
        if (all.size <= 1) return all

        // Ignore 'i' in leading 'gi' when another vowel follows
        val gFirst = all[0]
        if (slots[gFirst].base == 'i' && gFirst > 0 && slots[gFirst - 1].base == 'g') {
            all.removeAt(0)
        }
        return all
    }

    private fun chooseToneVowelIndex(vowelIndices: List<Int>): Int? {
        if (vowelIndices.isEmpty()) return null
        if (vowelIndices.size == 1) return vowelIndices[0]

        // 1. Compound 'ươ' always takes tone on 'ơ'
        for (k in 0 until vowelIndices.size - 1) {
            val i0 = vowelIndices[k]
            val i1 = vowelIndices[k + 1]
            if (slots[i0].base == 'u' && slots[i0].mod == 3 &&
                slots[i1].base == 'o' && slots[i1].mod == 3
            ) {
                return i1
            }
        }

        // 2. Modified vowels (â, ă, ê, ô, ơ, ư) take priority (last one for iê/yê/uô/uyên)
        for (k in vowelIndices.size - 1 downTo 0) {
            val idx = vowelIndices[k]
            if (slots[idx].mod in 1..3) return idx
        }

        // 3. Three or more vowels -> middle vowel
        if (vowelIndices.size >= 3) {
            return vowelIndices[vowelIndices.size / 2]
        }

        // 4. Two unmodified vowels
        val i0 = vowelIndices[0]
        val i1 = vowelIndices[1]
        val hasTrailingConsonant = i1 < slots.size - 1
        if (hasTrailingConsonant) return i1

        val pair = "${slots[i0].base}${slots[i1].base}"
        return if (pair == "oa" || pair == "oe" || pair == "uy") i1 else i0
    }

    private fun render(): String {
        val sb = StringBuilder(slots.size)
        for (s in slots) {
            val out = mapChar(s.base, s.mod, s.tone)
            sb.append(if (s.upper) out.uppercaseChar() else out)
        }
        return sb.toString()
    }

    private fun mapChar(base: Char, mod: Int, tone: Int): Char {
        if (base == 'd' && mod == 4) return 'đ'
        val table = VOWEL_TABLE["$base$mod"] ?: return base
        return table[tone.coerceIn(0, 5)]
    }

    companion object {
        private val VOWELS = setOf('a', 'e', 'i', 'o', 'u', 'y')

        private val TONE_KEYS = mapOf(
            'z' to 0,
            's' to 1,
            'f' to 2,
            'r' to 3,
            'x' to 4,
            'j' to 5
        )

        // [none, sắc, huyền, hỏi, ngã, nặng]
        private val VOWEL_TABLE = mapOf(
            "a0" to charArrayOf('a', 'á', 'à', 'ả', 'ã', 'ạ'),
            "a1" to charArrayOf('â', 'ấ', 'ầ', 'ẩ', 'ẫ', 'ậ'),
            "a2" to charArrayOf('ă', 'ắ', 'ằ', 'ẳ', 'ẵ', 'ặ'),
            "e0" to charArrayOf('e', 'é', 'è', 'ẻ', 'ẽ', 'ẹ'),
            "e1" to charArrayOf('ê', 'ế', 'ề', 'ể', 'ễ', 'ệ'),
            "i0" to charArrayOf('i', 'í', 'ì', 'ỉ', 'ĩ', 'ị'),
            "o0" to charArrayOf('o', 'ó', 'ò', 'ỏ', 'õ', 'ọ'),
            "o1" to charArrayOf('ô', 'ố', 'ồ', 'ổ', 'ỗ', 'ộ'),
            "o3" to charArrayOf('ơ', 'ớ', 'ờ', 'ở', 'ỡ', 'ợ'),
            "u0" to charArrayOf('u', 'ú', 'ù', 'ủ', 'ũ', 'ụ'),
            "u3" to charArrayOf('ư', 'ứ', 'ừ', 'ử', 'ữ', 'ự'),
            "y0" to charArrayOf('y', 'ý', 'ỳ', 'ỷ', 'ỹ', 'ỵ')
        )

        /** Verifies 20 standard Vietnamese Telex Unicode cases; returns list of failures (empty = PASS). */
        fun selfTest(): List<String> {
            val cases = listOf(
                "Tieengs" to "Tiếng",
                "Vieetj" to "Việt",
                "Dduowcj" to "Được",
                "Nguowif" to "Người",
                "quoocs" to "quốc",
                "giuwax" to "giữa",
                "hoaf" to "hoà",
                "nuowcs" to "nước",
                "ddang" to "đang",
                "laij" to "lại",
                "tis" to "tí",
                "aaa" to "aa",
                "ass" to "as",
                "ddd" to "dd",
                "VIEETJ" to "VIỆT",
                "nguoifw" to "người",
                "quas" to "quá",
                "giowf" to "giờ",
                "gif" to "gì",
                "huowngs" to "hướng"
            )
            val failures = ArrayList<String>()
            val engine = TelexEngine()
            for ((input, expected) in cases) {
                engine.clear()
                var actual = ""
                for (c in input) actual = engine.processChar(c)
                if (actual != expected) {
                    failures.add("$input -> got '$actual', expected '$expected'")
                }
            }
            return failures
        }
    }
}
