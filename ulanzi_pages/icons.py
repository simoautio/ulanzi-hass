"""Built-in 8x8 icons, usable as b:<name>. One letter per pixel, see PALETTE."""

PALETTE = {
    ".": "000000", "w": "ffffff", "k": "8a8f98", "y": "ffd21e", "o": "ff7a00", "r": "ff2a2a",
    "g": "2ee66b", "b": "2a7fff", "c": "38d6ff", "n": "a8642a", "p": "c05cff",
}

ART = {
    "sun": "..y..y.. y......y ..yyyy.. .yyyyyy. .yyyyyy. ..yyyy.. y......y ..y..y..",
    "moon": "...yy... ..yy.... .yy..... .yy..... .yy..... .yyy..y. ..yyyyy. ...yyy..",
    "cloud": "........ ...ww... ..wwww.. .wwwwww. wwwwwwww wwwwwwww .wwwwww. ........",
    "partly": ".y..y... ..yy.... .yyyww.. ..ywwww. .wwwwwww wwwwwwww .wwwwww. ........",
    "rain": "..kkk... .kkkkk.. kkkkkkk. kkkkkkkk ........ b..b..b. .b..b..b ........",
    "snow": "..kkk... .kkkkk.. kkkkkkk. kkkkkkkk ........ w..w..w. ........ .w..w..w",
    "thunder": "..kkk... .kkkkk.. kkkkkkkk ...yy... ..yy.... .yyyy... ...yy... ..y.....",
    "fog": "........ kkkkkk.. ........ ..kkkkkk ........ kkkkkk.. ........ ..kkkkkk",
    "wind": "........ ....cc.. ......c. cccccc.. ........ ccccccc. .......c .....cc.",
    "thermometer": "...ww... ..w..w.. ..w..w.. ..wrrw.. ..wrrw.. .wrrrrw. .wrrrrw. ..wwww..",
    "drop": "...b.... ...bb... ..bbbb.. .bbbbbb. .bbbbbb. .bbbbbb. ..bbbb.. ........",
    "fire": "...o.... ..oo.o.. ..ooooo. .oooyoo. .ooyyoo. .oyyyyo. .oyyyyo. ..oooo..",
    "bolt": "....yy.. ...yy... ..yy.... .yyyyy.. ...yy... ..yy.... .yy..... .y......",
    "plug": "..w..w.. ..w..w.. .wwwwww. .wwwwww. .wwwwww. ..wwww.. ...ww... ...ww...",
    "battery": "..wwww.. .wwwwww. .w....w. .wggggw. .wggggw. .wggggw. .wggggw. .wwwwww.",
    "solar": "......yy ......yy bbbbbbb. bwbwbwb. bbbbbbb. bwbwbwb. bbbbbbb. ...kk...",
    "euro": "..yyyy.. .yy..yy. yyyy.... .yy..... yyyy.... .yy..yy. ..yyyy.. ........",
    "home": "...rr... ..rrrr.. .rrrrrr. rrrrrrrr .wwwwww. .ww..ww. .ww..ww. .ww..ww.",
    "door": ".nnnnnn. .nnnnnn. .nnnnnn. .nnnnyn. .nnnnnn. .nnnnnn. .nnnnnn. .nnnnnn.",
    "bulb": "..yyyy.. .yyyyyy. .yyyyyy. .yyyyyy. ..yyyy.. ..kkkk.. ..kkkk.. ...kk...",
    "car": "........ ..cccc.. .cwccwc. cccccccc cccccccc .kk..kk. .kk..kk. ........",
    "washer": "wwwwwwww wbwwwwrw wwwwwwww ww.cc.ww w.cccc.w w.cccc.w ww.cc.ww wwwwwwww",
    "person": "...ww... ..wwww.. ...ww... .wwwwww. w.wwww.w ..wwww.. ..w..w.. ..w..w..",
    "calendar": ".w....w. wwwwwwww rrrrrrrr wwwwwwww w.w.w.ww wwwwwwww w.w.w.ww wwwwwwww",
    "bell": "...yy... ..yyyy.. ..yyyy.. .yyyyyy. .yyyyyy. yyyyyyyy ........ ...yy...",
    "mail": "........ wwwwwwww ww....ww w.w..w.w w..ww..w w......w wwwwwwww ........",
    "music": "...ppppp ...p...p ...p...p ...p...p .ppp.ppp pppp.ppp .pp...p. ........",
    "wifi": "........ .cccccc. c......c ..cccc.. .c....c. ...cc... ...cc... ........",
    "heart": ".rr..rr. rrrrrrrr rrrrrrrr rrrrrrrr .rrrrrr. ..rrrr.. ...rr... ........",
    "check": "........ .......g ......gg g....gg. gg..gg.. .gggg... ..gg.... ........",
    "cross": "r......r .r....r. ..r..r.. ...rr... ...rr... ..r..r.. .r....r. r......r",
    "warning": "...yy... ..yyyy.. ..y..y.. .yy..yy. .yy..yy. yyyyyyyy yyy..yyy yyyyyyyy",
    "up": "...gg... ..gggg.. .gggggg. gggggggg ...gg... ...gg... ...gg... ...gg...",
    "down": "...rr... ...rr... ...rr... ...rr... rrrrrrrr .rrrrrr. ..rrrr.. ...rr...",
}


def to_hex(art: str) -> str:
    rows = art.split()
    assert len(rows) == 8 and all(len(r) == 8 for r in rows), art
    return "".join(PALETTE[c] for r in rows for c in r)


# name -> 384 hex characters (8x8, RRGGBB)
BUILTIN = {f"b:{name}": to_hex(art) for name, art in ART.items()}
