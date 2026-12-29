# Where the seasonal scenes come from

`scenes.py` models four seasons, Easter, Christmas and a birthday in Blender, in the same painted wood as the child's frame. The birthday is on its own, with nothing behind it, so it can lie over any season. `make.py` turns the renders into the files the screen uses.

You need Python 3.13, then `pip install bpy shapely pillow`. In this folder:

1. `python scenes.py winter,spring,summer,autumn,easter,christmas,birthday 40`. That takes about 20 minutes on two cores.
2. `python make.py`
