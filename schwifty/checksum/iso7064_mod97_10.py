from schwifty import checksum


# Angola (AO)
# Bosnia and Herzegovina (BA)
# Montenegro (ME)
# North Macedonia (MK)
# Portugal (PT)
# Serbia (RS)
# Slovenia (SI)
# East Timor (TL)
# Kosovo (XK)
@checksum.register("AO", "BA", "ME", "MK", "PT", "RS", "SI", "TL", "XK")
class DefaultAlgorithm(checksum.ISO7064_mod97_10):
    name = "default"
