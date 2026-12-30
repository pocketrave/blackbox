"""v084: a MIDI note does not switch Song Mode on.

Stock: a note 2..35 on the Global In channel (2..33 = section 1..32, 34 / 35 = previous / next section) posts UI message
0x90, and its handler 0x0809B900 switches Song Mode on when it is off. In Song Mode the song plays the sequences, so
the clip grid stops working until Song Mode is switched off or a preset is loaded. The Korg's PLAY button (note 15) did
this with Ctrl Surface = None.

`cbz r0, 0x0809B914` (Song Mode off: switch it on) now goes to the function's return 0x0809B910. With Song Mode on,
which the user does on the SONG page, the notes select sections as in stock.
"""
SITE = 0x0809B90C
ORIG = bytes.fromhex("10b1")                   # cbz r0, 0x0809B914
NEW = bytes.fromhex("00b1")                    # cbz r0, 0x0809B910
