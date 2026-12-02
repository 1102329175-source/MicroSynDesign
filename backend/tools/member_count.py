"""Read explicit quantities without treating sample IDs or report counts as community sizes."""
import re
from unicodedata import normalize


DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
UNITS = {"十": 10, "百": 100, "千": 1000}
NUMBER = r"(-?\d+|[零〇一两二三四五六七八九十百千]+)"
MEMBERS = r"(?:个|位|名|株|种)?\s*(?:模拟|虚构|SIM\s*)?(?:成员|菌株|模块|菌种|members?|strains?)"
QUANTITY = re.compile(r"(?<![\w.\-])" + NUMBER + r"\s*" + MEMBERS, re.ASCII | re.IGNORECASE)
CHANGE = re.compile(r"(?:改成|改为|换成|调整为|增加到|减到|那就|就按|还是|就用|设为)\s*" + NUMBER
                    + r"\s*(?:个|位|株|名)?(?=[吧啊呢好了，,。.!！?？\s]|$)")
RELATIVE = re.compile(r"(?:再|多)?(增加|添加|加|多|减少|减|少)\s*" + NUMBER
                      + r"\s*(?:个|位|株|名)?(?:模拟)?(?:成员|菌株)?(?=[吧啊呢好了，,。.!！?？\s]|$)")
BARE = re.compile(NUMBER + r"\s*(?:个|位|株|名)?(?:就行|就好|可以|好了|吧|啊|呢)?[。.!！?？\s]*")


def integer(value: str) -> int:
    if value.lstrip("-").isdigit():
        return int(value)
    total = digit = 0
    for char in value:
        if char in UNITS:
            total += (digit or 1) * UNITS[char]
            digit = 0
        else:
            digit = digit * 10 + DIGITS[char]
    return total + digit


def requested_count(text: str, *, context_size: int | None = None) -> int | None:
    content = normalize("NFKC", text).strip()
    # Compare positions so a correction later in the same sentence wins.
    found = [(match.start(1), integer(match[1])) for pattern in (QUANTITY, CHANGE)
             for match in pattern.finditer(content)]
    if context_size is not None:
        for match in RELATIVE.finditer(content):
            delta = integer(match[2])
            if match[1] in {"减少", "减", "少"}:
                delta = -delta
            found.append((match.start(2), context_size + delta))
        bare = BARE.fullmatch(content)
        if bare:
            return integer(bare[1])
    return max(reversed(found), key=lambda item: item[0])[1] if found else None
