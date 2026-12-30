# Where the child's frame gets its pictures

- `scenes.py` models the three themes and the wooden rings in Blender, using `tools/real_things/lib.py`.
- `make.py` cuts the stickers out, as if from vinyl, and puts everything in the integration.
- Home puts them together, in `frame_picture.py`. It draws one picture in full colour, and mixes it from six inks for e-paper.

The stickers, and the pictures for chores and presents, are [Fluent Emoji](https://github.com/microsoft/fluentui-emoji), the 3D ones, by Microsoft, under the MIT licence. They were picked by hand, because the whole set has knives, bottles and cigarettes in it. The scenes were made for Inglenook.

You need Python 3.13, `pip install pillow fonttools brotli playwright` with Chrome, and for the scenes `pip install bpy shapely`. In this folder:

1. `npm pack @lobehub/fluent-emoji-3d @iconify-json/fluent-emoji-flat @iconify-json/fluent-emoji-high-contrast @fontsource/fredoka`, and unpack them as `fluent`, `names`, `lines` and `fredoka`. Only the names come from the second.
2. `python scenes.py meadow,space,sea,parts 72`. That took about 20 minutes on two cores.
3. `python make.py`
