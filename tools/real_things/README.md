# Where the pictures come from

Everything on the family's screen that looks real was made for Inglenook, in Blender, by these scripts. Nothing is a photograph or came from anywhere else.

You need Python 3.13, then `pip install bpy numpy pillow fonttools brotli`. Work in this folder:

1. Make a folder called `renders`, and put `libre-franklin-600.ttf` beside the scripts.
2. `python things.py frame clock calendar slate papers timer wall`
3. `python pins.py`
4. `python cork.py 2560 1440 14 renders/cork.png`
5. `python post.py` turns them into the WebP files the screen uses.

It takes about 25 minutes on two processor cores.
