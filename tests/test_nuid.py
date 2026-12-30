from pynats.nuid import MAX_SEQ, NUID


def test_ids_are_unique_for_large_sequences():
    nuid = NUID()
    # float division used to round neighbouring values to the same id
    nuid._inc = 62
    nuid._seq = MAX_SEQ - 62 * 2000

    ids = {bytes(nuid.next_()) for _ in range(1000)}

    assert len(ids) == 1000
