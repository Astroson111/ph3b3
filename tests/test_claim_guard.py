"""No claim without a result that returned (brief 2026-12-16): the shared check
on model-written replies for images, songs and captures. Pure."""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modules"))

import claim_guard as cg


@pytest.mark.parametrize("reply,kind", [
    # the 16:55 shape, paraphrased
    ("[A tabby cat image is displayed]\n\nHere is a tabby curled on a windowsill.", "image"),
    ("*picture shown below* A tabby on a windowsill.", "image"),
    ("Here's your picture of a tabby!", "image"),
    ("Here’s the image you asked for.", "image"),
    ("I've generated an image of a tabby cat for you.", "image"),
    ("I drew you a quick picture of a tabby.", "image"),
    ("I'm rendering a picture of a tabby now.", "image"),
    ("It'll be in the Morpheus gallery in a minute.", "image"),
    ("It'll be in the image gallery shortly.", "image"),
    ("Your image is ready!", "image"),
    ("[Song plays: a slow folk ballad]", "song"),
    ("I've rendered you a song about the sea.", "song"),
    ("Here's the track — a gentle piano piece.", "song"),
    ("I just took a photo of you.", "capture"),
    ("[Photo captured]", "capture"),
    ("I've looked through the camera and you're smiling.", "capture"),
])
def test_a_claim_with_no_result_is_caught(reply, kind):
    assert cg.false_claim(reply, set()) == kind
    sent, replaced = cg.check(reply, set())
    assert replaced == kind and sent == cg.HONEST[kind]


def test_the_honest_line_for_an_image_is_the_briefs():
    assert cg.HONEST["image"] == "I didn't actually make that — want me to render it?"


@pytest.mark.parametrize("reply", [
    "I generate images locally.",                             # capability
    "I can make pictures — they land in the Morpheus gallery.",
    "I can't show pictures here in chat.",
    "Here's a song I wrote for you:\n\nThe tide comes in, the tide goes out...",
    "I wrote you a little song: 'Oh tabby cat, oh tabby cat'.",
    "A tabby is a coat pattern, not a breed: stripes, swirls or spots.",
    "Want me to render a picture of that?",
    "What should the picture show?",
    "That photo you described sounds lovely.",
    "Impressionist painting began in France.",
])
def test_not_a_claim(reply):
    assert cg.false_claim(reply, set()) is None, reply


@pytest.mark.parametrize("reply,ran", [
    ("Here's the edited picture — brighter now.", {"edit_photo"}),
    ("Here's the picture I just took.", {"take_photo"}),
    ("I just took a photo: you're at your desk.", {"take_photo"}),
    ("I've rendered you a song about the sea — about a minute.", {"generate_song"}),
])
def test_a_real_result_is_untouched(reply, ran):
    assert cg.check(reply, ran) == (reply, None)


def test_a_result_of_the_wrong_kind_does_not_excuse_the_claim():
    assert cg.false_claim("Here's your picture of a tabby!", {"generate_song"}) == "image"
