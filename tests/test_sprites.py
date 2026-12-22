import json

from ui.sprites import FALLBACK, MISSING_FILE, img_tag, missing_sprites, sprite_id, sprite_url


def test_missing_sprites_use_the_placeholder(data):
    saved = json.loads(MISSING_FILE.read_text(encoding="utf-8"))
    ids = {sprite_id(sp) for sp in data.species.values()}
    assert saved["checked"] == len(ids)              # the whole species.json was checked
    assert set(saved["missing"]) <= ids and saved["missing"] == sorted(saved["missing"])
    for sp in data.species.values():
        expected = FALLBACK if sprite_id(sp) in missing_sprites() else sprite_url(sp)
        assert f'src="{expected}"' in img_tag(sp)


def test_img_tag_has_no_event_handler_and_empty_alt(data):
    tag = img_tag(data.species["garchomp"])
    assert "onerror" not in tag and 'alt=""' in tag
    assert 'alt="a&quot;b"' in img_tag(data.species["garchomp"], 'a"b')
