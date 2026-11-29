from app.geometry import (
    Box, Candidate, ios, iou, is_slice_fragment, merge_detections, nms, numbering_order,
    point_in_polygon,
)


def test_iou_and_ios():
    a = Box(0, 0, 10, 10)
    b = Box(5, 0, 15, 10)
    assert abs(iou(a, b) - 50 / 150) < 1e-9
    inner = Box(2, 2, 4, 4)
    assert ios(inner, a) == 1.0
    assert iou(a, Box(20, 20, 30, 30)) == 0.0


def test_nms_keeps_highest_score():
    boxes = [Box(0, 0, 10, 10, 0.6), Box(1, 1, 11, 11, 0.9), Box(50, 50, 60, 60, 0.5)]
    kept = nms(boxes, 0.5)
    assert len(kept) == 2
    assert kept[0].score == 0.9


def test_slice_fragment_detection():
    slice_box = (500, 0, 1012, 512)
    # toca a borda esquerda interna (x=500) -> fragmento
    assert is_slice_fragment(Box(501, 100, 560, 300), slice_box, 2000, 512)
    # toca a borda superior, mas y=0 é borda da imagem -> não é fragmento
    assert not is_slice_fragment(Box(600, 0, 700, 200), slice_box, 2000, 512)
    # caixa no meio do fragmento
    assert not is_slice_fragment(Box(600, 100, 700, 300), slice_box, 2000, 512)


def test_merge_removes_truncated_duplicates():
    full = Candidate(Box(100, 100, 400, 700, 0.90), False)
    left_part = Candidate(Box(100, 100, 300, 700, 0.95), True)  # cortado em x=300
    right_part = Candidate(Box(280, 100, 400, 700, 0.93), True)  # cortado em x=280
    out = merge_detections([full, left_part, right_part])
    assert out == [full.box]


def test_merge_preserves_occluded_person():
    front = Candidate(Box(100, 100, 400, 700, 0.9), False)
    # pessoa parcialmente atrás, caixa pequena e completamente contida, NÃO truncada
    behind = Candidate(Box(300, 120, 390, 300, 0.6), False)
    out = merge_detections([front, behind])
    assert len(out) == 2


def test_merge_keeps_isolated_fragment():
    # pessoa cortada pela borda que só aparece como fragmento: deve contar
    frag = Candidate(Box(0, 0, 50, 100, 0.8), True)
    other = Candidate(Box(500, 500, 600, 700, 0.9), False)
    assert len(merge_detections([frag, other])) == 2


def test_merge_duplicate_whole_detections_from_neighbor_slices():
    a = Candidate(Box(100, 100, 200, 300, 0.9), False)
    b = Candidate(Box(102, 101, 201, 298, 0.85), False)
    assert len(merge_detections([a, b])) == 1


def test_point_in_polygon():
    square = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
    assert point_in_polygon(0.5, 0.5, square)
    assert not point_in_polygon(0.1, 0.5, square)
    assert not point_in_polygon(0.9, 0.9, square)
    tri = [[0, 0], [1, 0], [0, 1]]
    assert point_in_polygon(0.2, 0.2, tri)
    assert not point_in_polygon(0.8, 0.8, tri)


def test_numbering_reading_order():
    pts = [(1, 0.9, 0.1), (2, 0.1, 0.1), (3, 0.5, 0.5), (4, 0.1, 0.9)]
    assert numbering_order(pts) == [2, 1, 3, 4]
