"""v089: REC + PLAY switches on the COLUMN of the selected clip.

Stock: when recording starts, event handler 0x0809AC60 calls LaunchOrSnap 0x08098288(S, &selected desc) at 0x0809ACA8:
if 0xBE of the selected cell is 0 it switches that CELL on (SetParam + Notify), then it takes the CLEAR / UNDO snapshot
of the cell (0x08098254). In L3 the cell is only the storage of the clip. Every cell (r, c<4) holds clips of columns
c+1 and c+5, and the cells of rows 0-1 are at the same time the players of the 8 columns, so
  - column 6 row 2 (stored in cell (0,1)) switched on column 2;
  - a clip stored in rows 2-3 / column 4 switched on a silent cell, which SILP (v073) switched off again.
In both cases the clip's own column stayed off, so the take did not play.

RECL replaces that call. With a clip selected (sel_n <= 9) whose column host is off, and no request waiting, it writes
the normal launch request of the clip (LAUNCH takes it later in the same pass or in the next one: the clip is streamed
to the host and the host is switched on, quantized, as after a tap). A column that is already on is left alone, as stock
leaves a cell alone that is on. Then the stock snapshot, always. Without the descriptor array or with sel_k > 7: stock.
"""
import thumb as T
import phase5 as P5
import launch as LA
import touch as TC

STOCK = 0x08098288                           # LaunchOrSnap(S, desc*)
SNAP = 0x08098254                            # (S, desc*): the CLEAR / UNDO snapshot of the cell
SITE = 0x0809ACA8                            # its call when recording starts
ORIG = bytes.fromhex("fdf7eefa")


def recl(va, L, hosts_va):
    """(r0 = S, r1 = &desc) as STOCK. Clobbers r0-r3; r4-r7 kept."""
    c = T.push_lo([4, 5, 6, 7], lr=True)     # 20 B
    c += T.sub_sp_imm(4)                     # 24 B: sp 8-aligned at every bl
    c += T.mov_reg(4, 0)
    c += T.mov_reg(5, 1)
    c += T.ldr_imm32(7, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(7, 7, 0)
    c += T.cmp_imm(7, 0)
    c += T.b_cond(va + len(c), "eq", L.get("stock", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(7, 0)                     # r7 = mod state
    c += T.movs_imm8(0, TC.SEL_OFF)
    c += T.add_reg(0, 7)
    c += T.ldrb_imm(6, 0, 1)                 # sel_n
    c += T.ldrb_imm(0, 0, 0)                 # sel_k
    c += T.cmp_imm(0, 7)
    c += T.b_cond(va + len(c), "hi", L.get("stock", va))
    c += T.cmp_imm(6, 9)                     # a header is selected: no clip to launch
    c += T.b_cond(va + len(c), "hi", L.get("snap", va))
    c += T.lsls_imm(1, 0, 8)
    c += T.orrs_reg(6, 1)                    # r6 = k<<8 | n
    c += T.ldr_imm32(1, hosts_va)
    c += T.lsls_imm(0, 0, 3)
    c += T.add_reg(1, 0)
    c += T.ldr_imm(0, 1, 4)
    c += T.ldr_imm32(1, LA.SESSION)
    c += T.add_reg(0, 1)                     # host pattern-0 record
    c += T.movs_imm8(1, 0xBE)
    c += T.bl(va + len(c), LA.GETPARAM)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "ne", L.get("snap", va))     # the column is on
    c += T.ldr_imm(0, 7, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "ne", L.get("snap", va))     # a request is waiting: keep it
    c += T.movs_imm8(0, LA.REQ_LAUNCH >> 30)
    c += T.lsls_imm(0, 0, 30)
    c += T.orrs_reg(0, 6)
    c += T.str_imm(0, 7, 0)
    L["snap"] = va + len(c)
    c += T.mov_reg(1, 5)
    c += T.mov_reg(0, 4)
    c += T.bl(va + len(c), SNAP)
    c += T.b_short(va + len(c), L.get("out", va))
    L["stock"] = va + len(c)
    c += T.mov_reg(1, 5)
    c += T.mov_reg(0, 4)
    c += T.bl(va + len(c), STOCK)
    L["out"] = va + len(c)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def model(desc, sel_k, sel_n, host_on, request):
    """-> (request word afterwards, 'snap' | 'stock')"""
    if not desc or sel_k > 7:
        return request, "stock"
    if sel_n > 9 or host_on or request:
        return request, "snap"
    return LA.REQ_LAUNCH | sel_k << 8 | sel_n, "snap"
