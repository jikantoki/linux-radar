"""距離・方位の計算"""
import math

EARTH_R = 6371008.8  # m


def distance_m(lat1, lon1, lat2, lon2):
    """2点間の距離（ハバーサイン, m）"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2):
    """地点1から地点2への方位（北=0, 時計回り, 0〜360）"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def angle_diff(a, b):
    """2つの方位の差（0〜180）"""
    d = abs((a - b) % 360.0)
    return 360.0 - d if d > 180.0 else d


def axis_diff(a, axis):
    """進行方向 a と、向きを問わない道路の軸 axis との差（0〜90）"""
    d = angle_diff(a, axis)
    return 180.0 - d if d > 90.0 else d


def bbox_deg(lat, radius_m):
    """半径 radius_m を覆う緯度・経度の幅（度）"""
    dlat = radius_m / 111320.0
    dlon = radius_m / (111320.0 * max(0.2, math.cos(math.radians(lat))))
    return dlat, dlon
