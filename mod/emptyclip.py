"""v088: an empty clip is never armed and never keeps playing.

Tapping an empty clip only selects it (v030), but a column host that was already enabled kept its clip when the
clip's notes were deleted afterwards (piano roll, CLEAR, or REC + PLAY on an empty row-4 clip, where stock enables
the cell itself). The grid then drew the white launch marker and the progress bar on an empty tile, PLAY started it,
and a tap could not switch it off (an empty clip only selects).

COLSTATE (paint.py, empty_table_va) writes the marker as MARK_EMPTY (0xFE, never a row) when the marked clip has no
notes: no white frame. EMPS (defaultTask C3 chain, before LAUNCH, every UI pass while SEQS is shown) disables such
hosts: SetParam(host pattern-0 record, 0xBE, 0) + Notify(ENGINE, code, 0, 0), the mod's column stop without the
preset-modified flag; repaint when a column was stopped. A host is left alone when
  - it is not enabled (player +0x5B == 0), or its marked clip has notes;
  - another clip with notes still plays there (the empty clip is only queued): it is stopped once it is reached;
  - it is being recorded into (transport recording and player +0x51, engine param 0x6E): recording into an empty
    clip works as before, and an empty take is stopped when recording ends;
  - a launch / stop request or a preset load is waiting.
Only in SEQS (mode 0x2C): in the piano roll a clip can be emptied and refilled while it plays."""
import thumb as T
import phase5 as P5
import launch as LA
import paint as PT
import silent as SIL

MODE, MODE_SEQS = 0x8CA4, 0x2C
MARK_EMPTY = PT.MARK_EMPTY
IS_RECORDING = 0x080525D8                    # (transport) -> != 0 while playing and recording; a leaf
P_ENABLE, P_REC = 0x5B, 0x51                 # player bytes


def emps(va, L, hosts_va, table_va, colstate_va, findp_va, dirty_va):
    """Every UI pass. Clobbers r0-r3; r4-r7 kept."""
    c = T.push_lo([4, 5, 6, 7], lr=True)     # 20 B
    c += T.sub_sp_imm(4)                     # 24 B: sp 8-aligned at every bl; [sp] = columns stopped
    c += T.ldr_imm32(7, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(7, 7, 0)
    c += T.cmp_imm(7, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(7, 0)                     # r7 = mod state
    c += T.ldr_imm(0, 7, 0)
    c += T.cmp_imm(0, 0)                     # LAUNCH has a request to take: the next pass
    c += T.b_cond_w(va + len(c), "ne", L.get("out", va))
    c += T.ldr_imm32(0, LA.SESSION + MODE)
    c += T.ldrb_imm(0, 0, 0)
    c += T.cmp_imm(0, MODE_SEQS)
    c += T.b_cond_w(va + len(c), "ne", L.get("out", va))
    c += T.ldr_imm32(0, SIL.PM_PEND)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.ldrb_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)                     # a preset load is queued / parsing
    c += T.b_cond_w(va + len(c), "ne", L.get("out", va))
    c += T.str_sp(0, 0)
    c += T.movs_imm8(4, 0)                   # r4 = k
    L["loop"] = va + len(c)
    c += T.mov_reg(0, 4)
    c += T.bl(va + len(c), colstate_va)
    c += T.lsls_imm(0, 4, 2)
    c += T.adds_imm8(0, PT.COL_OFF)
    c += T.add_reg(0, 7)
    c += T.ldrb_imm(1, 0, 1)
    c += T.cmp_imm(1, MARK_EMPTY)
    c += T.b_cond_w(va + len(c), "ne", L.get("next", va))
    c += T.ldrb_imm(1, 0, 0)                 # play_n
    c += T.cmp_imm(1, 9)
    c += T.b_cond(va + len(c), "hi", L.get("idle", va))
    c += T.movs_imm8(2, 10)                  # a clip plays: does it have notes?
    c += T.muls(2, 4)
    c += T.adds_reg(2, 2, 1)
    c += T.lsls_imm(2, 2, 1)
    c += T.ldr_imm32(3, table_va)
    c += T.add_reg(3, 2)
    c += T.ldrh_imm(3, 3, 0)
    c += T.ldr_imm32(2, LA.SESSION + 0x1C)
    c += T.add_reg(3, 2)
    c += T.ldr_imm(3, 3, 0)
    c += T.cmp_imm(3, 0)
    c += T.b_cond_w(va + len(c), "ne", L.get("next", va))
    L["idle"] = va + len(c)
    c += T.ldr_imm32(6, hosts_va)
    c += T.lsls_imm(0, 4, 3)
    c += T.add_reg(6, 0)                     # r6 = &hosts[k] {code, pattern-0 record offset}
    c += T.ldr_imm(0, 6, 0)
    c += T.bl(va + len(c), findp_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("next", va))
    c += T.mov_reg(5, 0)                     # r5 = player
    c += T.adds_imm8(5, P_REC)
    c += T.ldrb_imm(0, 5, P_ENABLE - P_REC)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("next", va))
    c += T.ldrb_imm(0, 5, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("stop", va))
    c += T.ldr_imm32(0, PT.CORE_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.bl(va + len(c), IS_RECORDING)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "ne", L.get("next", va))
    L["stop"] = va + len(c)
    c += T.movs_imm8(2, 0)
    c += T.movs_imm8(1, 0xBE)
    c += T.ldr_imm(0, 6, 4)
    c += T.ldr_imm32(3, LA.SESSION)
    c += T.add_reg(0, 3)
    c += T.bl(va + len(c), LA.SETPARAM)
    c += T.movs_imm8(3, 0)
    c += T.movs_imm8(2, 0)
    c += T.ldr_imm(1, 6, 0)
    c += T.ldr_imm32(0, LA.ENGINE)
    c += T.bl(va + len(c), LA.NOTIFY)
    c += T.movs_imm8(0, 1)
    c += T.str_sp(0, 0)
    L["next"] = va + len(c)
    c += T.adds_imm8(4, 1)
    c += T.cmp_imm(4, 8)
    c += T.b_cond_w(va + len(c), "ne", L.get("loop", va))
    c += T.ldr_sp(0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.bl(va + len(c), dirty_va)
    L["out"] = va + len(c)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c
