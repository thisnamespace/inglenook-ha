# Pretend photos

A real [Immich](https://immich.app) with nothing of yours in it, for trying the photos on a spare Home
Assistant. `make.py` draws about 50 pictures of beaches, boats, hills and cakes, gives each a day and a
place, and puts them in three albums: one shared with Jo, one shared with Gran, and one with nobody.

It needs Docker, about 4 GB of memory and a few gigabytes of disk. It can be seen only from the computer
it's on and from the Home Assistant beside it.

```
TRIAL_NETWORK=<the network Home Assistant's container is on> docker compose up -d
docker cp make.py <Home Assistant's container>:/tmp/make.py
docker exec <Home Assistant's container> python3 /tmp/make.py http://pretend-photos:2283 /config
```

Put `tools/pretend_services` in `custom_components`, add `pretend_services:` to `configuration.yaml` and
restart Home Assistant, and it sets the library up with the key that `make.py` left.

`docker compose down -v` takes it away, photos and all.
