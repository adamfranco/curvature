# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from curvature import geomath

# Reference values below were computed in 50-digit precision (mpmath) on the
# same sphere of radius 6373000 m.

def test_distance_on_earth_same_point():
  assert geomath.distance_on_earth(44.4748631, -73.2088773, 44.4748631, -73.2088773) == 0

def test_distance_on_earth_short_distance():
  # These points are about 1.3 cm apart. The old law-of-cosines formula
  # couldn't resolve them and returned 0, after once failing with a math
  # domain error.
  assert geomath.distance_on_earth(47.86242430000005, 7.8065880000000005, 47.86242420000014, 7.806588099999998) == pytest.approx(0.0133944113880274, rel=1e-9)

def test_distance_on_earth_one_degree_of_latitude():
  assert geomath.distance_on_earth(0, 0, 1, 0) == pytest.approx(111229.833229599, rel=1e-12)

def test_distance_on_earth_city_block():
  assert geomath.distance_on_earth(44.47486310000014, -73.20887729999983, 44.47606690000014, -73.20894139999983) == pytest.approx(133.995088521131, rel=1e-9)

def test_distance_on_earth_antipodes():
  assert geomath.distance_on_unit_sphere(0, 0, 0, 180) == pytest.approx(3.141592653589793, rel=1e-12)

from curvature.geomath import Units

@pytest.mark.parametrize('units, expected', [('m', 1609), ('km', 1.609), ('mi', 1)])
def test_units_convert(units, expected):
    assert Units(units).convert(1609) == pytest.approx(expected)

def test_units_rejects_unknown_units():
    with pytest.raises(ValueError):
        Units('ft')
