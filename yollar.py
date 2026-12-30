"""Web sürümünün dosya yolları. Diğer modüller sadece yollar.veri(...) kullanır."""

import os
import tempfile

# Sunucuda yazılabilir bir klasör. VERI_KLASORU verilmezse geçici klasör kullanılır.
VERI_KLASORU = os.environ.get("VERI_KLASORU") or os.path.join(tempfile.gettempdir(), "akilli_birikim_web")
os.makedirs(VERI_KLASORU, exist_ok=True)


def veri(ad):
    return os.path.join(VERI_KLASORU, ad)
