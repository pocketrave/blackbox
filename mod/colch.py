"""v074: the external keyboard plays through the selected clip's COLUMN host (column MIDI channel for every clip).

Stock: the MIDI node sends a keyboard note on the "MIDI Seq" channel (node +0x348) to the player whose code is node
+0x29C, the "selected sequence". +0x29C is written only by param 0xAF, posted by the UI:
  - SelectSeqCell 0x08098328: ParamPost(ENGINE, 0x400, 0xAF, code of the new cell) at 0x0809837A;
  - 0x0809B834 (preset load 0x0809CECE, REC toggle 0x080A1CF6, 0x0809B918): the same post of [S+0x1C] at 0x0809B860.
ParamPost 0x0804C59C(r0 engine, r1 0x400, r2 id, r3 value, [sp] 0, [sp+4] 0); value = 1<<16 | row<<8 | col.
L3 stores most clips in a stock cell that is not their column's host (every cell (r, c<4) holds clips of columns
c+1 and c+5; cells (r, 4) have no player), so the keyboard played another column's instrument / channel, or nothing.
Research: .superpowers/sdd/2026-11-01-column-midi-channel/research.md.

AFW wraps both posts: with the descriptor array present and sel_k (mod state +80) <= 7, r3 := L3HOSTS[sel_k].code.
r0-r2 and both stack arguments are unchanged; then a tail branch to ParamPost (it returns to the stock caller).
[S+0x1C] and UI 0xC0 are not touched: INFO, the editors, edit sync and the recording target stay on the clip's record.

AFP = one 0xAF post through AFW (ParamPost(ENGINE, 0x400, 0xAF, H(0) fallback)). SELCLIP calls it on the two paths
where it does not call SelectSeqCell (header selected, [S+0x8CC1] == 1); HSEL (header tap) tail-calls it. So the
keyboard follows every selection change.
"""
import thumb as T
import phase5 as P5
import launch as LA
import touch as TC

PARAMPOST = 0x0804C59C
POST_SITES = ((0x0809837A, bytes.fromhex("b4f70ff9")),      # SelectSeqCell
              (0x0809B860, bytes.fromhex("b0f79cfe")))      # 0x0809B834: preset load, REC toggle
PARAM_SELSEQ = 0xAF
POST_R1 = 0x400
FALLBACK_CODE = 1 << 16                                     # cell (0,0) = H(0), the stock default [S+0x1C] = 0x100


def afw(va, L, l3hosts_va):
    """ParamPost wrapper: only r3 may change; r0-r2, the stack args and lr are passed through. Clobbers flags."""
    c = T.push_lo([0, 1])
    c += T.ldr_imm32(0, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))      # descriptor array not there yet: stock value
    c += T.ldr_imm32(1, LA.STATE_OFF + TC.SEL_OFF)
    c += T.add_reg(0, 1)
    c += T.ldrb_imm(0, 0, 0)                                # sel_k
    c += T.cmp_imm(0, 7)
    c += T.b_cond(va + len(c), "hi", L.get("out", va))
    c += T.ldr_imm32(1, l3hosts_va)
    c += T.lsls_imm(0, 0, 3)                                # 8 B per entry <II code, rec>
    c += T.adds_reg(1, 1, 0)
    c += T.ldr_imm(3, 1, 0)                                 # r3 = code of host H(sel_k)
    L["out"] = va + len(c)
    c += T.pop_lo([0, 1])
    c += T.bw(va + len(c), PARAMPOST)
    return c


def afp(va, L, afw_va):
    """One 0xAF post through AFW. Clobbers r0-r3 (AAPCS); r4-r11 kept."""
    c = T.push_lo([4], lr=True)
    c += T.sub_sp_imm(8)                                    # sp stays 8-aligned (16 B below the entry sp)
    c += T.movs_imm8(0, 0)
    c += T.str_sp(0, 0)
    c += T.str_sp(0, 4)
    c += T.ldr_imm32(0, LA.ENGINE)
    c += T.movw(1, POST_R1)
    c += T.movs_imm8(2, PARAM_SELSEQ)
    c += T.ldr_imm32(3, FALLBACK_CODE)
    c += T.bl(va + len(c), afw_va)
    c += T.add_sp_imm(8)
    c += T.pop_lo([4], pc=True)
    return c


def model(desc_present, sel_k, r3):
    """Python model of AFW: the value ParamPost receives."""
    import l3map as L3M
    if not desc_present or sel_k > 7:
        return r3
    return L3M.host(sel_k)[0]
