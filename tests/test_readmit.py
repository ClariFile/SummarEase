"""Lines the reader's OCR junk filter dropped come back only when they are plainly text (owner, 2026-12-06)."""
import pytest

from summarease.readmit import plausible, readmit
from summarease.reader import DocumentRecord, UnitRecord


@pytest.mark.parametrize("line", ["Contact: plots@example.org", "Ref. A-17", "Fee $12.50 per plot", "$278.50",
                                  "see example.org/plots", "Interface Fa0/2", "Call +95 555 0142", "11:34 PM,",
                                  "Opens 9 a.m. daily"])
def test_plainly_textual_lines_come_back(line):
    assert plausible(line)


@pytest.mark.parametrize("line", ["ttiZHii", "| a", "Feevemiags.oF", "oe Le 12", "A1", "", "Only plain words here",
                                  "PM"])
def test_noise_short_tokens_and_word_lines_stay_out(line):
    assert not plausible(line)        # plain-word lines stay the reader's decision


def unit(lines, ocr_text):
    u = UnitRecord(index=1, kind="page", text="", native_chars=0, text_area=0, image_area=1,
                   nonrepeated_image_area=1, suspected_unread=True, suspect_rule="r", ocr_status="done",
                   ocr_text=ocr_text, ocr_discarded_chars=40)
    u.ocr_layout = [{"picture": 0, "region": None,
                     "blocks": [{"bbox": None, "lines": [{"text": t, "bbox": None, "size": 0, "kept": k}
                                                         for t, k in lines]}]}]
    return u


def record(*units):
    return DocumentRecord(format="pdf", unit="page", unit_count=len(units), metadata={}, template_lines=[],
                          recurring_lines=[], running_lines=[], first_page_lines=[], units=list(units))


def test_a_dropped_line_comes_back_in_its_place_and_stays_ocr():
    u = unit([("Opening hours", True), ("Contact: plots@example.org", False), ("ttiZHii", False),
              ("Gates close at dusk", True)], "Opening hours\nGates close at dusk")
    readmit(record(u))
    assert u.ocr_text == "Opening hours\nContact: plots@example.org\nGates close at dusk"
    assert u.ocr_discarded_chars == 40 - len("Contact:plots@example.org") and not u.text


def test_a_picture_judged_all_junk_and_a_record_without_ocr_are_left_alone():
    u = unit([("Contact: plots@example.org", False)], None)
    readmit(record(u))
    assert u.ocr_text is None and readmit(None) is None
