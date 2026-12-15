from app.core.contracts import Purpose

NOTICE_VERSION = "privacy-v2"
PURPOSE_TEXT = {
    Purpose.IDENTITY_CHECK: ("Verify this customer's identity.", "এই গ্রাহকের পরিচয় যাচাই করা।"),
    Purpose.HOME_DELIVERY: ("Share the name and address needed to deliver an order.", "অর্ডার পৌঁছে দিতে প্রয়োজনীয় নাম ও ঠিকানা শেয়ার করা।"),
    Purpose.PROMO_SMS: ("Use the customer's phone number to deliver promotional texts.", "অফারের বার্তা পাঠাতে গ্রাহকের ফোন নম্বর ব্যবহার করা।"),
}
COMMON_TEXT = (
    "The choice stays active until you withdraw it. The company retains records under its applicable retention policy. "
    "DataGhor sends only the fields needed for the selected purpose to a registered recipient. "
    "Use Withdraw in your privacy settings to stop future consent-based sharing.",
    "আপনি প্রত্যাহার না করা পর্যন্ত এই পছন্দ কার্যকর থাকবে। প্রতিষ্ঠানের প্রযোজ্য নীতি অনুযায়ী রেকর্ড রাখা হয়। "
    "ডাটাঘর নিবন্ধিত প্রাপককে শুধু নির্বাচিত উদ্দেশ্যে প্রয়োজনীয় তথ্য পাঠায়। "
    "ভবিষ্যতে সম্মতিভিত্তিক তথ্য শেয়ার বন্ধ করতে গোপনীয়তা সেটিংস থেকে প্রত্যাহার করুন।",
)


def notice_text(purpose: Purpose, language: str) -> str:
    index = int(language == "bn")
    return PURPOSE_TEXT[purpose][index] + " " + COMMON_TEXT[index]
