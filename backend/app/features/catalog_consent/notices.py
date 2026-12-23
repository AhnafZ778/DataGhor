from app.core.contracts import Purpose

NOTICE_VERSION = "privacy-v3"
PURPOSE_TEXT = {
    Purpose.IDENTITY_CHECK: ("Verify your identity.", "আপনার পরিচয় যাচাই করা।"),
    Purpose.HOME_DELIVERY: ("Share your name and address for delivery.", "ডেলিভারির জন্য আপনার নাম ও ঠিকানা শেয়ার করা।"),
    Purpose.PROMO_SMS: ("Send offers to your phone.", "আপনার ফোনে অফারের বার্তা পাঠানো।"),
}


def notice_text(purpose: Purpose, language: str) -> str:
    return PURPOSE_TEXT[purpose][int(language == "bn")]
