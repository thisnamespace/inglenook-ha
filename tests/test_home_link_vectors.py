"""The messages both sides agreed on, opened by the code that's going to open them.

They came from the app's side. Each is opened with the key it was sealed to, its signature is
checked, and the same bytes are made again. Then the ways one could be altered or moved, each of
which must not open."""
import hashlib
import hmac
import json
from pathlib import Path

import pytest

from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from custom_components.inglenook import link_message, link_seal
from custom_components.inglenook.link_seal import TO_HOME, TO_PHONE, HomeKeys, NotOpened, from_text, header

KEPT = json.loads((Path(__file__).parent / "home_link_vectors.json").read_text())
HOME, PHONE = (HomeKeys(*(bytes.fromhex(KEPT[whose][key]) for key in ("seal", "sign"))) for whose in ("home", "phone"))
VECTORS = {each["envelope"]["kind"]: each for each in KEPT["vectors"]}
SIZES = {"link": 169, "fridge": 701, "changes": 459, "control": 105, "secure": 148, "charts": 121, "spoken": 323, "visitors": 135, "logos": 90, "pin": 478}
MADE_AGAIN = [kind for kind in SIZES if "once" in VECTORS[kind]]  # the rest came without the one-time key they were sealed with


def _open(way, envelope, *, box=None, **more):
    envelope = {**envelope, **more}
    about = header(way, *(envelope[key] for key in ("kind", "phone", "n", "t")))
    box = box or from_text(envelope["box"])
    sender, reader = (PHONE, HOME) if way == TO_HOME else (HOME, PHONE)
    link_seal.is_from(sender.sign, from_text(envelope["sig"], 64), box, about)
    return reader.open(box, about)


def test_the_keys():
    for whose, keys in (("home", HOME), ("phone", PHONE)):
        assert (keys.seal.hex(), keys.sign.hex()) == (KEPT[whose]["seal_public"], KEPT[whose]["sign_public"])
    code = json.loads(KEPT["code"])
    assert (from_text(code["seal"], 32), from_text(code["sign"], 32)) == (HOME.seal, HOME.sign)
    link = json.loads(VECTORS["link"]["plain"])
    assert (from_text(link["seal"], 32), from_text(link["sign"], 32)) == (PHONE.seal, PHONE.sign)


@pytest.mark.parametrize("kind", SIZES)
def test_it_opens_and_says_what_it_should(kind):
    its = VECTORS[kind]
    said = _open(its["way"], its["envelope"])
    assert said == its["plain"].encode() and len(said) == SIZES[kind]
    assert link_message.read(json.dumps(its["envelope"]).encode(), kind).n == its["envelope"]["n"]
    link_message.read_json(said)


@pytest.mark.parametrize("kind", MADE_AGAIN)
def test_the_same_bytes_are_made_again(kind):
    """HPKE by hand, with the one-time key they used: the lengths, labels and order are RFC 9180's."""
    its = VECTORS[kind]
    envelope = its["envelope"]
    about = header(its["way"], *(envelope[key] for key in ("kind", "phone", "n", "t")))
    once, reader = X25519PrivateKey.from_private_bytes(bytes.fromhex(its["once"])), (HOME if its["way"] == TO_HOME else PHONE).seal
    enc = once.public_key().public_bytes_raw()

    def pull(salt, label, key, suite):
        return hmac.digest(salt or bytes(32), b"HPKE-v1" + suite + label + key, "sha256")

    def push(key, label, info, long, suite):
        info, out, last = long.to_bytes(2, "big") + b"HPKE-v1" + suite + label + info, b"", b""
        for n in range(1, long // 32 + 2):
            last = hmac.digest(key, last + info + bytes([n]), hashlib.sha256)
            out += last
        return out[:long]

    kem, suite = b"KEM\x00\x20", b"HPKE\x00\x20\x00\x01\x00\x03"
    shared = push(pull(b"", b"eae_prk", once.exchange(X25519PublicKey.from_public_bytes(reader)), kem), b"shared_secret", enc + reader, 32, kem)
    context = b"\0" + pull(b"", b"psk_id_hash", b"", suite) + pull(b"", b"info_hash", about, suite)
    secret = pull(shared, b"secret", b"", suite)
    box = enc + ChaCha20Poly1305(push(secret, b"key", context, 32, suite)).encrypt(push(secret, b"base_nonce", context, 12, suite), its["plain"].encode(), b"")
    assert box == from_text(envelope["box"])


@pytest.mark.parametrize("kind", SIZES)
def test_what_must_not_open(kind):
    its = VECTORS[kind]
    way, envelope, box = its["way"], its["envelope"], from_text(its["envelope"]["box"])
    other = TO_PHONE if way == TO_HOME else TO_HOME
    for more in ({"n": envelope["n"] + 1}, {"t": envelope["t"].replace("00Z", "01Z").replace("04Z", "05Z")}, {"kind": "leave"}, {"phone": envelope["phone"][:-1] + "6"}):
        with pytest.raises(NotOpened):
            _open(way, envelope, **more)
        about = header(way, *({**envelope, **more}[key] for key in ("kind", "phone", "n", "t")))
        with pytest.raises(NotOpened):  # and the box refuses by itself, whatever the signature says
            (HOME if way == TO_HOME else PHONE).open(box, about)
    with pytest.raises(NotOpened):
        _open(other, envelope)
    for at in (0, 31, 32, len(box) // 2, len(box) - 1):
        changed = bytearray(box)
        changed[at] ^= 1
        with pytest.raises(NotOpened):
            _open(way, envelope, box=bytes(changed))
        about = header(way, *(envelope[key] for key in ("kind", "phone", "n", "t")))
        with pytest.raises(NotOpened):
            (HOME if way == TO_HOME else PHONE).open(bytes(changed), about)


def test_only_the_picture_came_without_its_one_time_key():
    assert set(SIZES) - set(MADE_AGAIN) == {"pin"}


def test_what_was_asked_aloud_is_sealed_again_inside():
    """To that phone, for that question. Home's own key doesn't open it."""
    its = KEPT["said"]
    (one,) = json.loads(VECTORS["spoken"]["plain"])["spoken"]
    phone, box = VECTORS["spoken"]["envelope"]["phone"], from_text(one["box"])
    assert (one["id"], one["at"]) == (its["id"], its["at"])
    about = header(TO_PHONE, "said", phone, its["id"], its["at"])
    assert PHONE.open(box, about) == its["plain"].encode()
    for keys, other in ((HOME, about), (PHONE, header(TO_PHONE, "said", phone, its["id"][:-1] + "0", its["at"])), (PHONE, header(TO_PHONE, "spoken", phone, 13, "2026-12-30T18:21:00Z"))):
        with pytest.raises(NotOpened):
            keys.open(box, other)


def test_an_answer_to_message_seven_isnt_one_to_message_eight():
    about = header(TO_PHONE, "changes", VECTORS["changes"]["envelope"]["phone"], 7, "2026-12-30T17:30:00Z")
    box = link_seal.seal_to(PHONE.seal, b"{}", about)
    assert PHONE.open(box, about) == b"{}"
    with pytest.raises(NotOpened):
        PHONE.open(box, header(TO_PHONE, "changes", VECTORS["changes"]["envelope"]["phone"], 8, "2026-12-30T17:30:00Z"))


def test_what_we_seal_and_sign_can_be_opened_by_them():
    about = header(TO_PHONE, "fridge", VECTORS["fridge"]["envelope"]["phone"], 7, "2026-12-30T08:10:01Z")
    box = link_seal.seal_to(PHONE.seal, b'{"at":"2026-12-30T08:10:01Z"}', about)
    Ed25519PublicKey.from_public_bytes(HOME.sign).verify(HOME.signed(box, about), about + b"\n" + box)
    suite = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.CHACHA20_POLY1305)
    assert suite.decrypt(box, X25519PrivateKey.from_private_bytes(bytes.fromhex(KEPT["phone"]["seal"])), info=about).startswith(b'{"at"')
    assert Ed25519PrivateKey.from_private_bytes(bytes.fromhex(KEPT["home"]["sign"])).public_key().public_bytes_raw() == HOME.sign
    assert HomeKeys.from_kept(HOME.kept()).seal == HOME.seal


@pytest.mark.parametrize("text", ["", None, 5, "a+b/", "YQ==", "YQ=", "Y", "é", " YQ", "YQ\n"])
def test_bytes_are_written_one_way_only(text):
    if text == "":
        assert from_text(text) == b""
        return
    with pytest.raises(NotOpened):
        from_text(text)
