from glitcher.sample import make_sample_image


def test_sample_is_rgba_deterministic_byte_for_byte_and_varied():
    a, b = make_sample_image(), make_sample_image()
    assert a.shape == (1000, 1600, 4) and a.dtype.name == "uint8"
    assert (a[..., 3] == 255).all()
    assert a.tobytes() == b.tobytes()
    assert len(set(map(tuple, a[::50, ::50, :3].reshape(-1, 3)))) > 50  # not flat
