"""Explicit bridge between the public Korean region codes and dashboard IDs."""
ENGLISH_BY_CODE = {
    1: "Seoul", 2: "Busan", 3: "Daegu", 4: "Incheon", 5: "Gwangju",
    6: "Daejeon", 7: "Ulsan", 8: "Sejong", 9: "Gyeonggi", 10: "Gangwon",
    11: "Chungbuk", 12: "Chungnam", 13: "Jeonbuk", 14: "Jeonnam",
    15: "Gyeongbuk", 16: "Gyeongnam", 17: "Jeju",
}


def region_code_number(value) -> int:
    """Accept the numeric legacy codes and the deployed KR01..KR17 codes."""
    code = int(str(value).strip().upper().removeprefix("KR"))
    if code not in ENGLISH_BY_CODE:
        raise ValueError(f"Unknown region code: {value}")
    return code


def region_id_for_code(value) -> str:
    return ENGLISH_BY_CODE[region_code_number(value)]
