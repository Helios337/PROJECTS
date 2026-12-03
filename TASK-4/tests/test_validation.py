from app.validation import (
    normalize_email,
    normalize_link,
    normalize_phone,
    safe_resume_name,
    validate_application,
    validate_resume,
)


def test_email_normalization():
    assert normalize_email("  ADA@Example.COM ") == "ada@example.com"


def test_phone_accepts_international_formats():
    for value in ["+1 (415) 555-0132", "+44 20 7946 0958", "415.555.0132", "+49-30-123456"]:
        _, error = normalize_phone(value)
        assert error is None


def test_phone_rejects_letters_and_short_numbers():
    assert normalize_phone("call me")[1]
    assert normalize_phone("12345")[1]
    assert normalize_phone("+1 415 555 0132 999999999")[1]


def test_link_normalization_and_safety():
    assert normalize_link("linkedin.com/in/ada") == ("https://linkedin.com/in/ada", None)
    assert normalize_link("https://example.com/work")[1] is None
    assert normalize_link("javascript:alert(1)")[1]
    assert normalize_link("not a link")[1]


def test_application_validation_long_values_are_capped():
    _, errors = validate_application(
        {
            "name": "A" * 81,
            "email": "ada@example.com",
            "phone": "+1 415 555 0132",
            "link": "example.com",
            "current_role": "Engineer",
            "why_fit": "x" * 2001,
        }
    )
    assert "name" in errors
    assert "why_fit" in errors


def test_resume_name_is_sanitized():
    assert safe_resume_name("../../etc/passwd.pdf") == "passwd.pdf"
    assert safe_resume_name('cv "final".pdf') == "cv _final_.pdf"


def test_resume_magic_bytes_are_checked():
    assert validate_resume("cv.pdf", b"%PDF-1.7 ok")[1] is None
    assert validate_resume("cv.docx", b"PK\x03\x04ok")[1] is None
    assert validate_resume("cv.pdf", b"<html>")[1]
    assert validate_resume("cv.exe", b"MZ")[1]
