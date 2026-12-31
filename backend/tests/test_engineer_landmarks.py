from PIL import Image, ImageDraw

from pip_engineer.landmarks import describe, profile


def test_profile_uses_subject_bounds_and_discards_internal_corners(tmp_path):
    photo = Image.new("RGBA", (260, 200))
    draw = ImageDraw.Draw(photo)
    draw.rectangle((25, 35, 224, 134), fill="red")
    draw.rectangle((85, 50, 140, 110), fill=(0, 0, 0, 0))
    cropped = photo.crop(photo.getbbox())
    assert profile(photo) == profile(cropped)
    assert "Width/height 2.000" in profile(photo)
    assert profile(photo).count("(") == 5
    file = tmp_path / "ref.png"
    photo.save(file)
    assert profile(photo) in describe([file])


def test_unusable_alpha_is_not_measured():
    assert not describe([])
    assert not profile(Image.new("RGB", (180, 180)))
    assert not profile(Image.new("RGBA", (180, 180)))
    im = Image.new("RGBA", (180, 180))
    ImageDraw.Draw(im).rectangle((40, 40, 45, 110), fill="black")
    assert not profile(im)


def test_a_swept_spike_is_measured_at_the_tip():
    im = Image.new("RGBA", (400, 240))
    ImageDraw.Draw(im).polygon([(0, 20), (200, 120), (399, 20), (200, 219)], fill="red")
    tips = profile(im).split("tips (x,y):")[-1]
    assert "(0,0)" in tips and "(100,0)" in tips
    assert "(50,50)" not in tips


def test_registration_finds_the_module_next_to_a_missing_tip(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from pip_engineer.landmarks import guidance, registration
    from pip_engineer.outline import mask
    from pip_premium_chatgpt.engine import ldraw, render

    model = tmp_path / "model.ldr"
    model.write_text("0 // west\n1 west\n0 // east\n1 east\n")
    empty = SimpleNamespace(low=np.zeros(3), high=np.zeros(3))
    monkeypatch.setattr(ldraw, "geometry", lambda _: empty)
    monkeypatch.setattr(
        render,
        "projection",
        lambda *args: (np.eye(3), 1, np.array([100, 100, 0]), None, None),
    )
    parts = [
        ldraw.Instance("3022", 1, np.array([x, 0, 0]), np.eye(3)) for x in (-70, 70)
    ]
    picture = Image.new("RGBA", (200, 200))
    ImageDraw.Draw(picture).rectangle((10, 10, 189, 189), fill="blue")
    target = mask(picture)
    actual = target.copy()
    actual[72:184, 184:] = False
    rows = registration(target, actual, picture, model, parts)
    assert rows[0]["section"] == "east" and rows[0]["kind"] == "missing"
    assert "east #3022" in guidance(rows)
    assert not registration(target, target, picture, model, parts)
    assert not registration(target, actual, picture, model, parts[:1])
