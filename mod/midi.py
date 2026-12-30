"""v043: MIDI notes 111-118 launch / stop the clip of L3 column 1-8 in the selected row (the blue marker's row),
exactly as a tap on that clip.

MIDIB (audioTask) sits in front of cave B at HOOK_B 0x0805004C (r7 = note, r6 = event {+0x10 velocity}). Pads are
served before this point, so normal playing is unaffected; only Global-channel note-ons reach it. Notes 111-118
with velocity > 0 increment prod[k] (mod state +2100+k) and are swallowed (stock does nothing with them); every
other note continues in cave B (109/110 preset switch).
MCONS (defaultTask, called in C3 before LAUNCH): if no launch/stop request is pending, take the lowest column with
prod[k] != seen[k], seen[k] += 1, and TAP(k, selected row). Lossless: audioTask only writes prod, defaultTask only
writes seen.
TAP(k, n) = TREL's decision after a tap on clip (k, n): refresh COLSTATE(k), move the selection to (k, n), SELCLIP;
an empty clip only selects; the playing clip -> stop; the white-marked clip -> stop if the column plays nothing
else, else select only; otherwise launch. Then repaint (DIRTY)."""
import thumb as T
import phase5 as P5
import launch as LA
import paint as PT
import colmenu as CM

NOTE_LO, NOTE_HI = 111, 118
PROD_OFF, SEEN_OFF = 2100, 2108             # mod state: u8 per column (2212 B free, previews end at 2100)
SEL_OFF = 80


def midib(va, L, cave_b_va, fill_lo=None, row2_lo=None):
    c = b""
    if fill_lo is not None:                  # v055: notes fill_lo..+7 = fill of column 1..8 if it plays the selected row
        import trig as TR
        c += T.cmp_imm(7, fill_lo)
        c += T.b_cond(va + len(c), "cc", L.get("nofill", va))
        c += T.cmp_imm(7, fill_lo + 7)
        c += T.b_cond(va + len(c), "hi", L.get("nofill", va))
        c += T.ldr_imm(3, 6, 0x10)
        c += T.cmp_imm(3, 0)
        c += T.b_cond_w(va + len(c), "eq", P5.NOTE_DONE)
        c += T.push_lo([0, 1, 2])
        c += T.ldr_imm32(0, P5.DESC_ARRAY_PTR)
        c += T.ldr_imm(0, 0, 0)
        c += T.cmp_imm(0, 0)
        c += T.b_cond(va + len(c), "eq", L.get("fdone", va))
        c += T.ldr_imm32(1, LA.STATE_OFF)
        c += T.add_reg(0, 1)
        c += T.mov_reg(1, 7)
        c += T.subs_imm8(1, fill_lo)         # column
        c = TR._row_plays(c, va, L, 0, 1, 2, 3, "fdone", "m")
        c = TR._bit(c, 1, 2)                 # r1 = 1 << column
        c += T.ldr_imm32(2, TR.MIDI_OFF)
        c += T.add_reg(2, 0)
        c += T.ldrb_imm(0, 2, 0)
        c += T.orrs_reg(0, 1)
        c += T.strb_imm(0, 2, 0)
        L["fdone"] = va + len(c)
        c += T.pop_lo([0, 1, 2])
        c += T.bw(va + len(c), P5.NOTE_DONE)
        L["nofill"] = va + len(c)
    if row2_lo is not None:
        return _midib2(c, va, L, cave_b_va, row2_lo)
    c += T.cmp_imm(7, NOTE_LO)
    c += T.b_cond(va + len(c), "cc", L.get("old", va))
    c += T.cmp_imm(7, NOTE_HI)
    c += T.b_cond(va + len(c), "hi", L.get("old", va))
    c += T.ldr_imm(3, 6, 0x10)               # velocity (r3 is reloaded by the displaced instruction anyway)
    c += T.cmp_imm(3, 0)
    c += T.b_cond_w(va + len(c), "eq", P5.NOTE_DONE)
    c += T.push_lo([0, 1])
    c += T.ldr_imm32(0, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("done", va))
    c += T.ldr_imm32(1, LA.STATE_OFF + PROD_OFF - NOTE_LO)
    c += T.add_reg(0, 1)
    c += T.adds_reg(0, 0, 7)                 # &prod[note - 111]
    c += T.ldrb_imm(1, 0, 0)
    c += T.adds_imm8(1, 1)
    c += T.strb_imm(1, 0, 0)
    L["done"] = va + len(c)
    c += T.pop_lo([0, 1])
    c += T.bw(va + len(c), P5.NOTE_DONE)
    L["old"] = va + len(c)
    c += T.bw(va + len(c), cave_b_va)
    return c


def mcons(va, L, tap_va, lastrow=False):
    c = T.push_lo([4, 5, 6], lr=True)        # 16 B
    c += T.ldr_imm32(4, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(4, 4, 0)
    c += T.cmp_imm(4, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(4, 0)                     # r4 = mod state
    c += T.ldr_imm(0, 4, 0)
    c += T.cmp_imm(0, 0)                     # a request is waiting for LAUNCH: next pass
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    c += T.movs_imm8(5, 0)                   # k
    L["scan"] = va + len(c)
    c += T.ldr_imm32(0, PROD_OFF)
    c += T.add_reg(0, 4)
    c += T.adds_reg(0, 0, 5)
    c += T.ldrb_imm(1, 0, 0)                 # prod[k]
    c += T.ldrb_imm(2, 0, SEEN_OFF - PROD_OFF)   # seen[k]
    c += T.cmp_reg(1, 2)
    c += T.b_cond(va + len(c), "ne", L.get("hit", va))
    c += T.adds_imm8(5, 1)
    c += T.cmp_imm(5, 8)
    c += T.b_cond(va + len(c), "ne", L.get("scan", va))
    c += T.b_short(va + len(c), L.get("out", va))
    L["hit"] = va + len(c)
    c += T.adds_imm8(2, 1)
    c += T.strb_imm(2, 0, SEEN_OFF - PROD_OFF)
    c += T.movs_imm8(0, SEL_OFF + 1)
    c += T.add_reg(0, 4)
    c += T.ldrb_imm(1, 0, 0)                 # the selected row
    if lastrow:                              # v047: a header is selected -> the clip row left behind (+108)
        c += T.cmp_imm(1, 0xFF)
        c += T.b_cond(va + len(c), "ne", L.get("rowok", va))
        c += T.ldrb_imm(1, 0, 108 - (SEL_OFF + 1))
        L["rowok"] = va + len(c)
    c += T.mov_reg(0, 5)
    c += T.bl(va + len(c), tap_va)
    L["out"] = va + len(c)
    c += T.pop_lo([4, 5, 6], pc=True)
    return c


def tap(va, L, table_va, colstate_va, selclip_va, dirty_va, nosel_arg=False):
    """(r0 k, r1 n[, r2 nosel: v075, != 0 = keep the selection, as on the clip page])."""
    c = T.push_lo([4, 5, 6, 7], lr=True)
    c += T.sub_sp_imm(4)
    if nosel_arg:
        c += T.str_sp(2, 0)
    c += T.mov_reg(5, 0)                     # r5 = k
    c += T.mov_reg(6, 1)                     # r6 = n
    c += T.ldr_imm32(7, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(7, 7, 0)
    c += T.cmp_imm(7, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("ret", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(7, 0)                     # r7 = mod state
    c += T.mov_reg(0, 5)
    c += T.bl(va + len(c), colstate_va)      # play / pending of column k, now
    if nosel_arg:                            # v075: a row-below note (103-110) keeps the selection
        c += T.ldr_sp(0, 0)
        c += T.cmp_imm(0, 0)
        c += T.b_cond(va + len(c), "ne", L.get("nosel", va))
    # v067: on the clip / info page (0x1E) or the keyboard (0x10) a MIDI launch keeps the selection (+80/+81) and
    # the edited record (no SELCLIP); the launch / stop decision below does not depend on the selection
    c += T.ldr_imm32(0, LA.SESSION + CM.MODE_OFF)
    c += T.ldrb_imm(0, 0, 0)
    c += T.cmp_imm(0, CM.MODE_PARAM)
    c += T.b_cond(va + len(c), "eq", L.get("nosel", va))
    c += T.cmp_imm(0, CM.MODE_KBD)
    c += T.b_cond(va + len(c), "eq", L.get("nosel", va))
    c += T.movs_imm8(0, SEL_OFF)
    c += T.add_reg(0, 7)
    c += T.strb_imm(5, 0, 0)                 # selection = (k, n): a tap always selects the clip
    c += T.strb_imm(6, 0, 1)
    c += T.bl(va + len(c), selclip_va)
    L["nosel"] = va + len(c)
    # an empty clip only selects (v030)
    c += T.movs_imm8(2, 10)
    c += T.muls(2, 5)
    c += T.adds_reg(2, 2, 6)
    c += T.lsls_imm(2, 2, 1)
    c += T.ldr_imm32(3, table_va)
    c += T.add_reg(3, 2)
    c += T.ldrh_imm(3, 3, 0)
    c += T.ldr_imm32(2, LA.SESSION + 0x1C)
    c += T.add_reg(3, 2)
    c += T.ldr_imm(3, 3, 0)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.lsls_imm(2, 5, 2)
    c += T.adds_imm8(2, PT.COL_OFF)
    c += T.add_reg(2, 7)
    c += T.ldrb_imm(3, 2, 0)                 # play_n
    c += T.cmp_reg(3, 6)
    c += T.b_cond(va + len(c), "eq", L.get("stop", va))
    c += T.ldrb_imm(3, 2, 1)                 # the white-marked clip (armed / pending)
    c += T.cmp_reg(3, 6)
    c += T.b_cond(va + len(c), "ne", L.get("launch", va))
    c += T.ldrb_imm(3, 2, 0)
    c += T.cmp_imm(3, 0xFF)                  # ... un-launches only when the column plays nothing else
    c += T.b_cond(va + len(c), "eq", L.get("stop", va))
    c += T.b_short(va + len(c), L.get("out", va))
    L["launch"] = va + len(c)
    c += T.lsls_imm(0, 5, 8)
    c += T.orrs_reg(0, 6)
    c += T.ldr_imm32(3, LA.REQ_LAUNCH)
    c += T.orrs_reg(0, 3)
    c += T.str_imm(0, 7, 0)
    c += T.b_short(va + len(c), L.get("out", va))
    L["stop"] = va + len(c)
    c += T.lsls_imm(0, 5, 8)
    c += T.ldr_imm32(3, LA.REQ_STOP)
    c += T.orrs_reg(0, 3)
    c += T.str_imm(0, 7, 0)
    L["out"] = va + len(c)
    c += T.bl(va + len(c), dirty_va)
    L["ret"] = va + len(c)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def c3m(va, L, va_c, va_mcons, va_launch):
    """HOOK_C: stock call + cave C (va_c), then MCONS, then LAUNCH (takes MCONS's request in the same pass)."""
    c = T.push_lo([4], lr=True)
    c += T.bl(va + len(c), va_c)
    c += T.push_lo([0, 1, 2, 3])
    c += T.bl(va + len(c), va_mcons)
    c += T.bl(va + len(c), va_launch)
    c += T.pop_lo([0, 1, 2, 3])
    c += T.pop_lo([4], pc=True)
    return c


# ---------------------------------------------------------------- v075: a second MIDI row
# prod[k] / seen[k] (mod state +2100+k / +2108+k) are split into two 4-bit counters: the low nibble counts notes
# 111-118 (the selected row, as v043), the high nibble notes ROW2_LO..+7 (103-110, the row below the selected row).
# audioTask writes only prod, defaultTask only seen; each nibble wraps on its own (lossless up to 15 pending).
ROW2_LO = 103
PRESET_PREV, PRESET_NEXT = 101, 102         # v075: preset previous / next (were 109 / 110)


def _lo_inc(c, va, L, rd, rt, tag):
    """rd = rd with its low nibble + 1 (mod 16), the high nibble kept. Uses rt."""
    c += T.movs_imm8(rt, 0xF)
    c += T.ands_reg(rt, rd)
    c += T.cmp_imm(rt, 0xF)
    c += T.b_cond(va + len(c), "ne", L.get(tag + "i", va))
    c += T.subs_imm8(rd, 0xF)
    c += T.b_short(va + len(c), L.get(tag + "s", va))
    L[tag + "i"] = va + len(c)
    c += T.adds_imm8(rd, 1)
    L[tag + "s"] = va + len(c)
    return c


def _midib2(c, va, L, cave_b_va, row2_lo):
    """v075 MIDIB tail: 111-118 -> prod[k] low nibble + 1; row2_lo..+7 -> prod[k] high nibble + 1; both swallowed
    (velocity 0 too); every other note -> cave B (101 / 102 preset switch)."""
    assert row2_lo + 8 == NOTE_LO
    c += T.cmp_imm(7, row2_lo)
    c += T.b_cond(va + len(c), "cc", L.get("old", va))
    c += T.cmp_imm(7, NOTE_HI)
    c += T.b_cond(va + len(c), "hi", L.get("old", va))
    c += T.ldr_imm(3, 6, 0x10)               # velocity (r3 is reloaded by the displaced instruction anyway)
    c += T.cmp_imm(3, 0)
    c += T.b_cond_w(va + len(c), "eq", P5.NOTE_DONE)
    c += T.push_lo([0, 1, 2])
    c += T.ldr_imm32(0, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("done", va))
    c += T.ldr_imm32(1, LA.STATE_OFF + PROD_OFF - NOTE_LO)
    c += T.add_reg(0, 1)
    c += T.adds_reg(0, 0, 7)                 # &prod[note - 111] (for 111-118)
    c += T.cmp_imm(7, NOTE_LO)
    c += T.b_cond(va + len(c), "cc", L.get("row2", va))
    c += T.ldrb_imm(1, 0, 0)
    c = _lo_inc(c, va, L, 1, 2, "p")
    c += T.strb_imm(1, 0, 0)
    c += T.b_short(va + len(c), L.get("done", va))
    L["row2"] = va + len(c)
    c += T.ldrb_imm(1, 0, NOTE_LO - row2_lo)  # &prod[note - 103] = r0 + 8
    c += T.adds_imm8(1, 0x10)
    c += T.strb_imm(1, 0, NOTE_LO - row2_lo)
    L["done"] = va + len(c)
    c += T.pop_lo([0, 1, 2])
    c += T.bw(va + len(c), P5.NOTE_DONE)
    L["old"] = va + len(c)
    c += T.bw(va + len(c), cave_b_va)
    return c


def mcons2(va, L, tap_va):
    """v075 MCONS: if no launch / stop request is pending, take the lowest column with a pending nibble (low =
    the selected row first, then high = the row below), seen nibble + 1, and TAP(k, row, nosel): row = the selected
    row (a header selected -> the clip row left behind, +108), + 1 for the high nibble with nosel = 1 (the
    selection and the yellow rows stay). Row > 9 (row 10 selected, high nibble): consumed, nothing else."""
    c = T.push_lo([4, 5, 6], lr=True)        # 16 B
    c += T.ldr_imm32(4, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(4, 4, 0)
    c += T.cmp_imm(4, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(4, 0)                     # r4 = mod state
    c += T.ldr_imm(0, 4, 0)
    c += T.cmp_imm(0, 0)                     # a request is waiting for LAUNCH: next pass
    c += T.b_cond_w(va + len(c), "ne", L.get("out", va))
    c += T.movs_imm8(5, 0)                   # k
    L["scan"] = va + len(c)
    c += T.ldr_imm32(0, PROD_OFF)
    c += T.add_reg(0, 4)
    c += T.adds_reg(0, 0, 5)
    c += T.ldrb_imm(1, 0, 0)                 # prod[k]
    c += T.ldrb_imm(2, 0, SEEN_OFF - PROD_OFF)   # seen[k]
    c += T.lsls_imm(3, 1, 28)
    c += T.lsls_imm(6, 2, 28)
    c += T.cmp_reg(3, 6)
    c += T.b_cond(va + len(c), "ne", L.get("hitlo", va))
    c += T.lsrs_imm(3, 1, 4)
    c += T.lsrs_imm(6, 2, 4)
    c += T.cmp_reg(3, 6)
    c += T.b_cond(va + len(c), "ne", L.get("hithi", va))
    c += T.adds_imm8(5, 1)
    c += T.cmp_imm(5, 8)
    c += T.b_cond(va + len(c), "ne", L.get("scan", va))
    c += T.b_short(va + len(c), L.get("out", va))
    L["hitlo"] = va + len(c)
    c = _lo_inc(c, va, L, 2, 3, "s")
    c += T.strb_imm(2, 0, SEEN_OFF - PROD_OFF)
    c += T.movs_imm8(6, 0)
    c += T.b_short(va + len(c), L.get("row", va))
    L["hithi"] = va + len(c)
    c += T.adds_imm8(2, 0x10)
    c += T.strb_imm(2, 0, SEEN_OFF - PROD_OFF)
    c += T.movs_imm8(6, 1)
    L["row"] = va + len(c)
    c += T.movs_imm8(0, SEL_OFF + 1)
    c += T.add_reg(0, 4)
    c += T.ldrb_imm(1, 0, 0)                 # the selected row
    c += T.cmp_imm(1, 0xFF)                  # v047: a header is selected -> the clip row left behind (+108)
    c += T.b_cond(va + len(c), "ne", L.get("rowok", va))
    c += T.ldrb_imm(1, 0, 108 - (SEL_OFF + 1))
    L["rowok"] = va + len(c)
    c += T.adds_reg(1, 1, 6)                 # + 1 for the second row
    c += T.cmp_imm(1, 9)
    c += T.b_cond(va + len(c), "hi", L.get("out", va))
    c += T.mov_reg(0, 5)
    c += T.mov_reg(2, 6)                     # nosel
    c += T.bl(va + len(c), tap_va)
    L["out"] = va + len(c)
    c += T.pop_lo([4, 5, 6], pc=True)
    return c


# v075: with TOOLS "MIDI triggered recording" on (MIDI node +0x345 != 0) stock acts on notes 100-104 (select
# previous / next pad, play / record / clear the selected pad) at 0x08050174, before the mod hook. Notes 101-104 are
# mod notes now (preset previous / next, row-below columns 1 / 2): PADSKIP sends them past the stock action (to
# 0x08050042, where stock goes after the action anyway). Note 100 keeps its stock action.
PADSKIP_SITE, PADSKIP_ORIG = 0x08050174, bytes.fromhex("a7f16403")    # sub.w r3, r7, #0x64
PADSKIP_BACK, PADSKIP_PAST = 0x08050178, 0x08050042


def padskip(va, L):
    c = T.cmp_imm(7, PRESET_PREV)
    c += T.b_cond(va + len(c), "cc", L.get("stock", va))
    c += T.cmp_imm(7, 104)                   # the last stock pad-action note
    c += T.b_cond_w(va + len(c), "ls", PADSKIP_PAST)
    L["stock"] = va + len(c)
    c += PADSKIP_ORIG
    c += T.bw(va + len(c), PADSKIP_BACK)
    return c
