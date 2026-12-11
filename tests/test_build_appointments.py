import pandas as pd
from processing.build_appointments import pname
def test_pname_strips_honorifics_and_accents():
    assert pname("Sir Alex Ferguson CBE") == "alex ferguson" and pname("Arsène Wenger OBE") == "arsene wenger"
