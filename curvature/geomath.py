import math
rad_earth_m = 6373000 # Radius of the earth in meters

class Units(object):
    units = 'm'

    def __init__(self, units):
        if units in ['mi', 'km', 'm']:
            self.units = units
        else:
            raise ValueError("units must be 'mi', 'km', or 'm'")

    def convert(self, value):
        if self.units == 'mi':
            return value / 1609
        elif self.units == 'km':
            return value / 1000
        elif self.units == 'm':
            return value
        else:
            raise ValueError("units must be 'mi', 'km', or 'm'")

def distance_on_earth(lat1, long1, lat2, long2):
    return distance_on_unit_sphere(lat1, long1, lat2, long2) * rad_earth_m

def distance_on_unit_sphere(lat1, long1, lat2, long2):
    """Return the angle between two points, in radians, with the haversine
    formula.

    The spherical law of cosines, used here before, takes the arccosine of a
    value within about 1e-11 of 1 for points a few metres apart, which loses
    most of a double's precision. Its lengths were off by up to centimetres,
    differed between platforms' math libraries, and threw off the radius of
    nearly straight stretches. Haversine stays accurate at short distances.
    """
    if lat1 == lat2 and long1 == long2:
        return 0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(long2 - long1)

    a = (math.sin(delta_phi / 2) ** 2 +
         math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2)
    # Rounding can push a just past 1 for nearly antipodal points.
    return 2 * math.asin(min(1.0, math.sqrt(a)))
