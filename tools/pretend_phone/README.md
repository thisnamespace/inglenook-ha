# A pretend phone

For trying the home link without the app. It's also the app's half of the link written as a
program: `phone.py` is how a message is sealed, signed and read, in about a hundred lines. It
shares no code with the integration.

You need Python 3.12 or later and `pip install "cryptography>=47"`.

First, in Home Assistant, press Configure on Inglenook, open **Phones linked to home** and
allow them. Try it on a spare Home Assistant before your own.

## The whole story

    python tools/pretend_phone family

It asks for three codes: two for Sam and one for Jo. For each, choose **Link a phone** on
Inglenook's page in Home Assistant, pick the name, say they're an adult, and copy the text under
the square code. It then says that it's linked, and you answer **Yes** in Home Assistant.

It sends three made-up fridges, tries what home must refuse, waits while you tick two things off
on the family screen, and prints what each phone heard. If you've ticked what Sam's phone may
control, it turns a light on or off and locks a door too. Anything that went wrong is marked
with `!`.

Add `--leave` to unlink all three at the end. Without it they stay, so you can look at the
screen.

## One thing at a time

Each pretend phone has a name and a key file of its own, in `.inglenook-pretend-phones` in your
home folder, so several can run at once.

    python tools/pretend_phone --as jos-phone link '{"inglenook":"home-link",…}' --name "Jo's phone" --person Jo
    python tools/pretend_phone --as jos-phone fridge
    python tools/pretend_phone --as jos-phone changes
    python tools/pretend_phone --as jos-phone things
    python tools/pretend_phone --as jos-phone control light.kitchen brightness 40
    python tools/pretend_phone --as jos-phone secure lock.front_door lock
    python tools/pretend_phone --as jos-phone sunset light.kitchen
    python tools/pretend_phone --as jos-phone charts
    python tools/pretend_phone --as jos-phone give Ella "Feed the cat" rocket
    python tools/pretend_phone --as jos-phone spoken
    python tools/pretend_phone --as jos-phone visitor
    python tools/pretend_phone --as jos-phone visitor spare_room 19 --nights 3
    python tools/pretend_phone --as jos-phone logos
    python tools/pretend_phone --as jos-phone logos example.com
    python tools/pretend_phone --as jos-phone leave

A real phone asks for Face ID or Touch ID before `secure`. This one only says that it did, which
is why a phone is linked only when an administrator says yes. The people, events and chores it
sends are invented.
