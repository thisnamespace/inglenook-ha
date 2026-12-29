# Where the framed board's pictures come from

The wood, the painted planks and the hook were made for Inglenook, in Blender. The bags and
the flowers are Microsoft's Fluent Emoji (MIT).

You need what `tools/real_things` and `tools/childs_frame` need, with the emoji unpacked in
`tools/childs_frame/fluent`. Then, in this folder:

1. `python scenes.py` makes the renders, in about three minutes.
2. `python make.py` turns them into the WebP files the screen uses.
