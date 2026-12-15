"""Furniture catalogue shared by the editor and the Blender scene builder."""

# The first three finishes in each palette are shown in the studio swatches.
_STYLES = {
    "avlu": (
        "Avlu",
        "Keten döşeme, ceviz ayaklar ve açık mermer.",
        {"linen": "d2bda4", "walnut": "724733", "marble": "eae5dc"},
    ),
    "japandi": (
        "Japandi",
        "Alçak, tek parçalı oturum ve açık ahşap tabla.",
        {
            "linen": "d5cbb7",
            "ash": "c4a379",
            "velvet": "666a50",
            "walnut": "ad8c67",
            "rust": "a99377",
            "seat": "a59c83",
            "blanket": "a0987f",
            "rug": "c5b89c",
        },
    ),
    "iskandinav": (
        "İskandinav",
        "İnce kollu kanepe, dışa açılan ayaklar ve oval sehpa.",
        {
            "linen": "e9e5da",
            "ash": "d3b591",
            "velvet": "7e97a4",
            "walnut": "baa185",
            "rust": "c0a485",
            "seat": "8298a1",
            "blanket": "909fa5",
            "rug": "c7caca",
        },
    ),
    "endustriyel": (
        "Endüstriyel",
        "Konyak rengi döşeme ve siyah kızak ayaklar.",
        {
            "linen": "9f5734",
            "walnut": "604536",
            "velvet": "424b4c",
            "rust": "b47647",
            "seat": "77736a",
            "blanket": "525557",
            "rug": "8e8375",
        },
    ),
    "retro": (
        "Retro",
        "Zeytin yeşili minderler, hardal tonları ve yuvarlak sehpa.",
        {
            "linen": "797747",
            "rust": "d78d32",
            "walnut": "764628",
            "velvet": "c36b4d",
            "seat": "b78342",
            "blanket": "b06c42",
            "rug": "b7a174",
        },
    ),
    "akdeniz": (
        "Akdeniz",
        "Kırık beyaz döşeme, mavi yastıklar ve kaideli taş sehpa.",
        {
            "linen": "ece2cb",
            "velvet": "4d8297",
            "marble": "e3ceb4",
            "walnut": "b3855e",
            "rust": "c57a58",
            "seat": "6e97a4",
            "blanket": "6b91a3",
            "rug": "d3b493",
        },
    ),
    "rustik": (
        "Rustik",
        "Geniş kollu kanepe, kalın ahşap tabla ve masif ayaklar.",
        {
            "linen": "bd9977",
            "walnut": "684332",
            "velvet": "6f7057",
            "rust": "aa5c42",
            "seat": "8f7a5d",
            "blanket": "89705c",
            "rug": "ac9172",
        },
    ),
    "art-deco": (
        "Art Deco",
        "Gece mavisi döşeme, bordo yastıklar ve pirinç halkalı sehpa.",
        {
            "linen": "303e56",
            "velvet": "753e52",
            "marble": "68777b",
            "walnut": "513927",
            "rust": "b98752",
            "seat": "673e50",
            "blanket": "73525e",
            "rug": "898182",
        },
    ),
    "minimal": (
        "Minimal",
        "Tek parça minder, gizli kaide ve ince, düz hatlı sehpa.",
        {
            "linen": "d3d0c7",
            "marble": "b8b8b1",
            "velvet": "60656a",
            "walnut": "514d46",
            "rust": "a19b8d",
            "seat": "878582",
            "blanket": "818283",
            "rug": "a8a6a0",
        },
    ),
    "klasik": (
        "Klasik",
        "Yüksek sırt, yuvarlak kollar ve tornalı kısa ceviz ayaklar.",
        {
            "linen": "c9aa83",
            "walnut": "674337",
            "velvet": "7d4747",
            "marble": "ded1bb",
            "rust": "ac815b",
            "seat": "947465",
            "blanket": "936b61",
            "rug": "ae8f76",
        },
    ),
}

FURNISHINGS = {
    key: {
        "name": name,
        "description": description,
        "colors": [f"#{color}" for color in list(colors.values())[:3]],
    }
    for key, (name, description, colors) in _STYLES.items()
}


def palette_overrides(style):
    """Return a fresh set of sRGB overrides for a non-default furnishing."""
    if style == "avlu" or style not in _STYLES:
        return {}
    return _STYLES[style][2].copy()
