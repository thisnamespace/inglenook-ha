# Where the child's frame gets its pictures

`make.py` draws the themes and turns the stickers into the six inks a colour e-paper screen has.

The stickers and the pictures for chores are [Fluent Emoji](https://github.com/microsoft/fluentui-emoji), the flat ones, by Microsoft, under the MIT licence. `make.py` lists the ones that were picked by hand, because the whole set has knives, bottles and cigarettes in it. The themes were drawn for Inglenook.

You need Python 3.13, Chrome and Node, then `pip install playwright pillow fonttools brotli`. In this folder:

1. `npm pack @iconify-json/fluent-emoji-flat @fontsource/fredoka`, and unpack them as `fluent` and `fredoka`.
2. `python make.py`
