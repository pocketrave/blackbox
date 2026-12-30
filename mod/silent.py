"""v073: keep the 12 non-host stock seq cells stopped ("silent clips").

L3 plays clips only through the 8 host cells (0,0..3) and (1,0..3). The other 12 cells, rows 2-3 cols 0-3 and
col 4, are clip storage, but each one keeps its own stock player. A preset with seqplayenable="1" (0xBE) on such a
cell started that player on PLAY, and the grid never showed it (research: .superpowers/sdd/2026-10-14-silent-clips).

SILC(r0 = notify) walks the 12 non-host cells. For each one with GetParam(pattern-0 record, 0xBE) != 0 it does
SetParam(record, 0xBE, 0); with notify != 0 also Notify(ENGINE, 1<<16 | row<<8 | col, 0, 0) (op 0x68, the stock
ToggleCellPlay disable). Returns r0 = number of cells cleared. No preset-modified flag, no repaint.
0xBE is a cell-level param: only the pattern-0 record holds a live value (sim, 1H01: patterns 1-3 all 0).

Two callers:
  - UPLW (migrate.uplw, once per load, before the stock upload-all loop): notify 0. The stock SendPattern of the
    same loop posts 0xBE = 0 to the engine afterwards.
  - SILP (defaultTask C3 chain, every UI pass, after LAUNCH): guard [0x2401F4FC] != 0 and no preset load pending
    (first byte of the PresetMgr pending-load name [[0x2401F508 + 0x390]] == 0); notify 1; repaint only when a
    cell was cleared.
"""
import thumb as T
import phase5 as P5
import launch as LA

PM_PEND = 0x2401F508 + 0x390                 # PresetMgr pending-load name: string obj {char *buf}; '' = no load


def is_host(row, col):
    return row < 2 and col < 4


def silc(va, L):
    """(r0 notify) -> r0 = cells cleared. Clobbers r0-r3; r4-r7 kept."""
    c = T.push_lo([4, 5, 6, 7], lr=True)     # 20 B
    c += T.sub_sp_imm(4)                     # 24 B: sp stays 8-aligned at every bl
    c += T.mov_reg(5, 0)                     # r5 = notify
    c += T.movs_imm8(6, 0)                   # r6 = cleared
    c += T.movs_imm8(4, 0)                   # r4 = cell index row*5 + col
    L["loop"] = va + len(c)
    c += T.movs_imm8(1, 5)
    c += T.udiv(0, 4, 1)                     # r0 = row
    c += T.muls(1, 0)
    c += T.subs_reg(1, 4, 1)                 # r1 = col
    c += T.cmp_imm(0, 2)
    c += T.b_cond(va + len(c), "cs", L.get("cell", va))    # rows 2-3: storage
    c += T.cmp_imm(1, 4)
    c += T.b_cond_w(va + len(c), "ne", L.get("next", va))  # a host
    L["cell"] = va + len(c)
    c += T.lsls_imm(2, 0, 8)
    c += T.orrs_reg(2, 1)
    c += T.movs_imm8(3, 1)
    c += T.lsls_imm(3, 3, 16)
    c += T.orrs_reg(2, 3)
    c += T.str_sp(2, 0)                      # [sp] = player code 1<<16 | row<<8 | col
    c += T.movw(2, 0x370)
    c += T.muls(2, 0)
    c += T.movs_imm8(3, 0xB0)
    c += T.muls(3, 1)
    c += T.adds_reg(2, 2, 3)
    c += T.ldr_imm32(3, LA.SESSION + 0x1C00)
    c += T.adds_reg(7, 2, 3)                 # r7 = pattern-0 record of the cell
    c += T.mov_reg(0, 7)
    c += T.movs_imm8(1, 0xBE)
    c += T.bl(va + len(c), LA.GETPARAM)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("next", va))
    c += T.movs_imm8(2, 0)
    c += T.movs_imm8(1, 0xBE)
    c += T.mov_reg(0, 7)
    c += T.bl(va + len(c), LA.SETPARAM)
    c += T.adds_imm8(6, 1)
    c += T.cmp_imm(5, 0)
    c += T.b_cond(va + len(c), "eq", L.get("next", va))
    c += T.movs_imm8(3, 0)
    c += T.movs_imm8(2, 0)
    c += T.ldr_sp(1, 0)
    c += T.ldr_imm32(0, LA.ENGINE)
    c += T.bl(va + len(c), LA.NOTIFY)
    L["next"] = va + len(c)
    c += T.adds_imm8(4, 1)
    c += T.cmp_imm(4, 20)
    c += T.b_cond_w(va + len(c), "ne", L.get("loop", va))
    c += T.mov_reg(0, 6)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def silp(va, L, silc_va, dirty_va):
    """Every UI pass (C3 chain, defaultTask). Clobbers r0-r3."""
    c = T.push_lo([4], lr=True)
    c += T.ldr_imm32(0, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(0, PM_PEND)
    c += T.ldr_imm(0, 0, 0)                  # char *buf
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldrb_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)                     # a preset load is queued / parsing: the next pass
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    c += T.movs_imm8(0, 1)
    c += T.bl(va + len(c), silc_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.bl(va + len(c), dirty_va)
    L["out"] = va + len(c)
    c += T.pop_lo([4], pc=True)
    return c


def model(be):
    """Python model: be = {(row, col): value} -> (new be, cleared cells in walk order)."""
    out, cl = dict(be), []
    for i in range(20):
        r, c = divmod(i, 5)
        if not is_host(r, c) and out.get((r, c), 0):
            out[(r, c)] = 0
            cl.append((r, c))
    return out, cl
