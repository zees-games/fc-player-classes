"""The painted tile strip fix_parts.py adds under a body's atlas: cloth, gear, camo, glove, face and side-marker tiles."""
import math
import numpy as np

STRIP = 256          # pixel rows added under the old atlas
CELL = 128           # tile size
CELLS = {}           # name -> (col, row) in the strip, row 0 is the lowest


def tile(name):
	return CELLS[name]


def noise(rng, h, w, scale):
	"""Smooth value noise, 0..1."""
	gh, gw = max(2, h // scale), max(2, w // scale)
	g = rng.random((gh + 1, gw + 1))
	ys = np.linspace(0, gh, h, endpoint=False)
	xs = np.linspace(0, gw, w, endpoint=False)
	y0, x0 = ys.astype(int), xs.astype(int)
	fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
	fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
	a = g[y0][:, x0] * (1 - fx) + g[y0][:, x0 + 1] * fx
	b = g[y0 + 1][:, x0] * (1 - fx) + g[y0 + 1][:, x0 + 1] * fx
	return a * (1 - fy) + b * fy


def weave(h, w, period, depth):
	y, x = np.mgrid[0:h, 0:w]
	a = (np.sin(x * 2 * math.pi / period) * np.sin(y * 2 * math.pi / period)) * 0.5 + 0.5
	return 1.0 - depth * (1.0 - a)


def fabric(rng, base, var=0.08, period=3, depth=0.25):
	n = noise(rng, CELL, CELL, 16) * 0.6 + noise(rng, CELL, CELL, 4) * 0.4
	f = weave(CELL, CELL, period, depth) * (1.0 + var * (n - 0.5) * 2)
	return np.clip(np.array(base)[None, None, :] * f[:, :, None], 0, 1)


def stitch_border(img, inset, col, dash=5):
	for i in range(inset, CELL - inset):
		if (i // dash) % 2 == 0:
			for (y, x) in ((inset, i), (CELL - 1 - inset, i), (i, inset), (i, CELL - 1 - inset)):
				img[y, x] = col
	return img


def to_srgb(lin):
	return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.clip(lin, 0.0031308, 1) ** (1 / 2.4) - 0.055)


def band_tile(rng):
	"""The side markers' cloth. The team shader draws a marker as the side colour times 0.75 + 2.5 x luma, clamped to
	0.75-1.1, so only luma 0-0.14 shows. That luma is LINEAR (the shader samples the atlas as source_color), so the cloth is
	painted in linear light and stored as sRGB: painted straight into sRGB it spanned 0.75-0.78 and every band drew as one
	flat red (FC judge, fc_swat D9). Folds and a coarse weave on the field, a dark stitched groove and a lighter hem."""
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	folds = noise(rng, CELL, CELL, 26) * 0.65 + noise(rng, CELL, CELL, 9) * 0.35
	folds = np.clip((folds - 0.5) * 2.2 + 0.5, 0, 1)
	g = 0.01 + 0.12 * folds
	g = g * weave(CELL, CELL, 6, 0.45) * (1.2 - 0.4 * yy / CELL)   # top lit, bottom in shade
	edge = np.minimum(np.minimum(xx, CELL - 1 - xx), np.minimum(yy, CELL - 1 - yy))
	hem = edge < 13
	g[hem] = 0.085 + 0.05 * weave(CELL, CELL, 4, 1.0)[hem]
	g[(edge >= 13) & (edge < 17)] = 0.0   # the hem's groove
	g = np.repeat(to_srgb(g)[:, :, None], 3, axis=2)
	return stitch_border(np.clip(g, 0, 1), 8, (0.0, 0.0, 0.0), 5)


def box_blur(a, r):
	"""Mean over a (2r+1) square, edges repeated."""
	for ax in (0, 1):
		p = np.concatenate([np.repeat(np.take(a, [0], ax), r + 1, ax), a, np.repeat(np.take(a, [-1], ax), r, ax)], ax)
		c = np.cumsum(p, axis=ax, dtype=np.float64)
		n = a.shape[ax]
		a = (np.take(c, range(2 * r + 1, n + 2 * r + 1), ax) - np.take(c, range(0, n), ax)) / (2 * r + 1)
	return a


def lift_black_cloth(rgb):
	"""SWAT: the kit's vest, belt, pouches and bag are one near-black cloth (0.13) that drew as a smooth navy block under game
	light (FC judge, fc_swat D2). Move that cloth to the plate carrier's ranger grey-green, a shade darker, with the kit's own
	detail stretched and a fine weave added. Only the kit's left half holds it; the camo's dark blots stay (smoothed mask)."""
	h, w = rgb.shape[:2]
	rng = np.random.default_rng(11)
	dark = (rgb.max(2) < 0.22) & (rgb.max(2) - rgb.min(2) < 0.055)
	dark[:, w // 2:] = False
	m = box_blur(dark.astype(np.float64), 3)
	m = np.clip((m - 0.55) / 0.3, 0, 1)[:, :, None]
	lum = rgb.mean(2)
	detail = np.clip(1.0 + (lum / np.maximum(box_blur(lum, 6), 0.02) - 1.0) * 2.0, 0.5, 1.6)
	yy, xx = np.mgrid[0:h, 0:w]
	rip = 0.95 + 0.1 * ((xx + yy) % 2)                 # a fine cordura weave: a 9 px ripstop grid drew as tartan on these stretched UVs
	wear = (0.84 + 0.32 * noise(rng, h, w, 14)) * (0.9 + 0.2 * noise(rng, h, w, 3))
	cloth = np.array((0.215, 0.222, 0.188))[None, None, :] * (detail * rip * wear)[:, :, None]
	print("black cloth lifted", round(float(m.mean()), 3))
	return np.clip(rgb * (1 - m) + cloth * m, 0, 1)


SHADE_LIFT = 0.09   # luma added to SWAT's darkest cloth and gear, fading to nothing at SHADE_KNEE
SHADE_KNEE = 0.45


def lift_shade(rgb):
	"""SWAT: vest, helmet and sleeves (median luma 0.2) drew near black in shade next to military's 0.28 (owner footage). Lift the
	luma of the darks and keep each texel's hue; the gain stops at 1.6, so the black gaps between the webbing stay black."""
	lum = rgb @ np.array((0.299, 0.587, 0.114))
	gain = np.minimum(1.0 + SHADE_LIFT * np.clip(1.0 - lum / SHADE_KNEE, 0, 1) / np.maximum(lum, 0.01), 1.6)
	return np.clip(rgb * gain[..., None], 0, 1)


GLOVE_LIFT = 1.22   # still dark brown in the shade of a real match at 1.0 (owner footage)


def glove_tile(rng):
	"""Coyote tactical glove, between a tan one (read as a gold object held at the hip: FC judge) and a dark one (no lighter than the rifle, so the hands were lost on it), back of the hand upward in the tile: knuckle pads, finger seams, stitching, a cuff band and a velcro strap."""
	g = fabric(rng, (0.34, 0.29, 0.215), 0.15, 3, 0.3)
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	for k in range(4):                                  # four knuckle pads, dark rubber with a highlight
		cx = 22 + k * 28
		d = np.hypot((xx - cx) / 12.0, (yy - 92) / 9.0)
		g[d < 1.0] = np.array((0.26, 0.22, 0.165)) * (1.25 - 0.4 * d[d < 1.0])[:, None]
		g[(d > 0.95) & (d < 1.2)] = (0.38, 0.32, 0.23)
	for k in range(1, 4):                                # finger seams
		g[40:78, k * 28 + 8:k * 28 + 10] *= 0.45
	g[70:76, :] = g[70:76, :] * 0.5                      # finger/palm seam
	g[28:44, :] = np.array((0.24, 0.21, 0.16)) * (0.85 + 0.3 * noise(rng, 16, CELL, 4))[:, :, None]   # cuff band
	g[44:56, 30:98] = (0.19, 0.18, 0.14)                  # velcro strap
	for x in range(0, CELL, 6):                          # stitching
		g[26:27, x:x + 3] = (0.5, 0.45, 0.35)
		g[44:45, x:x + 3] = (0.5, 0.45, 0.35)
		g[110:111, x:x + 3] = (0.5, 0.45, 0.35)
	return np.clip(g * GLOVE_LIFT, 0, 1)


def gear_tiles(rng, tiles):
	"""Hood, skin, shell, metal, cordura and olive."""
	tiles["hood"] = fabric(rng, (0.11, 0.11, 0.12), 0.25, 3, 0.4)
	skin = np.array((0.50, 0.37, 0.29))[None, None, :] * (0.94 + 0.12 * noise(rng, CELL, CELL, 24))[:, :, None]
	# at 0.74 it drew as a near-white patch in the goggles' opening: the shader adds self-fill to skin (FC judge, fc_swat D8)
	tiles["skin"] = np.clip(skin, 0, 1)
	h = np.array((0.15, 0.16, 0.135))[None, None, :] * (0.85 + 0.3 * noise(rng, CELL, CELL, 6))[:, :, None]
	h = h * (0.9 + 0.2 * rng.random((CELL, CELL)))[:, :, None]
	tiles["shell"] = np.clip(h, 0, 1)
	m = np.array((0.11, 0.11, 0.12))[None, None, :] * (0.8 + 0.4 * noise(rng, CELL, CELL, 5))[:, :, None]
	tiles["metal"] = np.clip(m, 0, 1)
	cord = fabric(rng, (0.25, 0.26, 0.22), 0.3, 4, 0.22)   # ranger grey-green: a near-black carrier lost its detail in shade (FC judge)
	for yy_ in range(10, CELL, 21):   # MOLLE webbing rows, so the vest reads as a carrier and not as stripes
		cord[yy_:yy_ + 3, :] *= 0.45
		cord[yy_ + 3:yy_ + 4, :] *= 1.4
		for xx_ in range(6, CELL, 16):   # the slots between the tacks
			cord[yy_:yy_ + 3, xx_:xx_ + 2] *= 1.6
	# a flat navy block at 2.4 m (FC judge 2026-12-17, #22491): broad light and dark wear patches and a dark binding round
	# every panel's edge, so the carrier's boxes read as sewn panels with shading of their own under the side's tint
	cord *= (0.82 + 0.36 * noise(rng, CELL, CELL, 3))[:, :, None]
	gy, gx = np.mgrid[0:CELL, 0:CELL]
	edge = np.minimum(np.minimum(gy, CELL - 1 - gy), np.minimum(gx, CELL - 1 - gx))
	cord[edge < 7] *= 0.5
	cord[(edge >= 7) & (edge < 9)] *= 1.35
	tiles["cordura"] = np.clip(cord, 0, 1)
	pouch = fabric(rng, (0.30, 0.31, 0.19), 0.18, 3, 0.35)
	tiles["olive"] = pouch


def eye_tiles(rng, tiles, body):
	"""The eye (SWAT: the goggles' smoked visor), webbing, lens, flaps, tan and plate."""
	eye = np.ones((CELL, CELL, 3)) * np.array((0.88, 0.86, 0.84))
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	r = np.hypot(yy - CELL / 2, xx - CELL / 2)
	eye[r < 30] = (0.30, 0.22, 0.14)
	eye[r < 28] = (0.16, 0.30, 0.42) if body == "swat" else (0.30, 0.18, 0.1)
	eye[r < 14] = (0.01, 0.01, 0.01)
	eye[(r < 8) & (xx < CELL / 2 - 4) & (yy < CELL / 2 - 4)] = (0.9, 0.9, 0.9)
	if body == "swat":   # the eye tile is unused on SWAT: it becomes the smoked visor of the goggles
		g = np.clip((yy / CELL) * 0.6 + 0.2, 0, 1)
		eye = np.stack([0.03 + 0.05 * g, 0.045 + 0.07 * g, 0.07 + 0.11 * g], axis=2)
		glare = np.clip(1.0 - np.abs((xx + yy * 0.7) - 70) / 9.0, 0, 1)[:, :, None] * np.array((0.45, 0.5, 0.55))
		glare += np.clip(1.0 - np.abs((xx + yy * 0.7) - 108) / 4.0, 0, 1)[:, :, None] * np.array((0.2, 0.22, 0.25))
		eye = np.clip(eye + glare + 0.02 * rng.random((CELL, CELL))[:, :, None], 0, 1)
	tiles["eye"] = eye
	web = fabric(rng, (0.2, 0.19, 0.13), 0.1, 2, 0.5)
	tiles["webbing"] = web
	lens = np.ones((CELL, CELL, 3)) * np.array((0.02, 0.05, 0.03))
	lens[r < 54] = (0.05, 0.4, 0.14)
	lens[r < 38] = (0.2, 0.75, 0.3)
	tiles["lens"] = lens
	tiles["flap"] = stitch_border(fabric(rng, (0.27, 0.28, 0.17), 0.2, 3, 0.35), 8, (0.13, 0.13, 0.08))
	tiles["cflap"] = stitch_border(fabric(rng, (0.22, 0.225, 0.2), 0.2, 2, 0.5), 8, (0.3, 0.3, 0.27))
	tiles["tan"] = fabric(rng, (0.42, 0.34, 0.22), 0.15, 3, 0.35)
	tiles["plate"] = np.clip(np.array((0.26, 0.27, 0.25))[None, None, :] * (0.8 + 0.4 * noise(rng, CELL, CELL, 8))[:, :, None], 0, 1)


CAMO_LIFT = 1.2   # the print as first painted fell to near black on the torso and arms in shade (FC judge)


def camo_print(rng, h, w):
	"""The military uniform's woodland print, h by w texels, float RGB."""
	cam = noise(rng, h, w, 8)
	cam2 = noise(rng, h, w, 16)
	camo = np.ones((h, w, 3)) * np.array((0.20, 0.25, 0.12))
	camo[cam > 0.56] = (0.31, 0.24, 0.13)
	camo[(cam2 < 0.42) & (cam < 0.56)] = (0.12, 0.15, 0.09)   # dark and pale kept close: black beside tan speckled at 3 m (FC judge)
	camo[cam < 0.30] = (0.34, 0.33, 0.20)
	return np.clip(camo * CAMO_LIFT * (0.94 + 0.12 * rng.random((h, w)))[:, :, None], 0, 1)


def military_kit(px):
	"""Repaint the military kit's own trousers and boots in its atlas (float RGB, bottom-up, 1024 square), in place.

	Trousers: a flat digital print beside the woodland jacket read as two sets (FC judge); their islands have the camo tile's texel
	scale, so the jacket's print goes straight over them. Boots: laces, seams and sole edge are painted at under 3% brightness and
	drew as a black mass in full sun; they are lifted over a dark leather."""
	rng = np.random.default_rng(11)   # its own draws: the strip's tiles stay as published
	px[512:, :231] = camo_print(rng, 512, 231) * (0.9 + 0.2 * noise(rng, 512, 231, 40))[:, :, None]
	boots = px[512:, 231:512]
	h, w = boots.shape[:2]
	leather = np.array((0.12, 0.105, 0.09)) * (0.86 + 0.28 * noise(rng, h, w, 5))[:, :, None]
	px[512:, 231:512] = leather + np.clip(boots.mean(axis=2, keepdims=True) * 2.6, 0, 0.18)


def camo_tiles(rng, tiles, body):
	"""The military uniform's camo."""
	# the uniform's camo at about half the old blot size (14/30 px): the vest back read as a coarse woodland next to the fine
	# trousers (FC judge, round 27 D4); sleeves, helmet and vest share it, so they stay one print
	tiles["camo"] = camo_print(rng, CELL, CELL)
	noise(rng, CELL, CELL, 4), noise(rng, CELL, CELL, 8)   # unused draws: they keep every later tile as it was published
	if body == "military":
		tiles.pop("eye")   # unused on this body: the strip is full
		tiles.pop("lens")   # swat goggles only
	if body == "swat":
		tiles.pop("camo")   # military helmet and sleeves only


def face_tile(rng):
	"""The balaclava's eye band: brows, eyes, nose and jaw shade over skin."""
	fc = np.ones((CELL, CELL, 3)) * np.array((0.64, 0.53, 0.47))[None, None, :]
	fc = fc * (0.94 + 0.12 * noise(rng, CELL, CELL, 20))[:, :, None]
	fy_, fx_ = np.mgrid[0:CELL, 0:CELL]
	def blob(cx, cy, rx, ry, col, k):
		m = np.clip(1.0 - np.hypot((fx_ - cx) / rx, (fy_ - cy) / ry), 0, 1)[:, :, None] * k
		return col, m
	for cx, cy, rx, ry, col, k in ((38, 82, 18, 5, (0.22, 0.12, 0.09), 0.9), (90, 82, 18, 5, (0.22, 0.12, 0.09), 0.9),  # brows
			(38, 70, 8, 5, (0.80, 0.74, 0.68), 0.7), (90, 70, 8, 5, (0.80, 0.74, 0.68), 0.7),   # eye whites
			(38, 70, 5, 5, (0.28, 0.2, 0.12), 1.0), (90, 70, 5, 5, (0.28, 0.2, 0.12), 1.0),   # irises
			(64, 50, 6, 18, (0.45, 0.28, 0.22), 0.55), (64, 38, 12, 4, (0.38, 0.2, 0.17), 0.6),  # nose bridge shade, nostrils
			(64, 20, 16, 4, (0.45, 0.17, 0.15), 0.9), (64, 8, 40, 7, (0.35, 0.25, 0.2), 0.45), (64, 118, 70, 22, (0.40, 0.30, 0.24), 0.7)):  # forehead under the rim   # mouth, jaw shade
		col, m = blob(cx, cy, rx, ry, col, k)
		fc = fc * (1 - m) + np.array(col)[None, None, :] * m
	return np.clip(fc * np.array((0.72, 0.69, 0.65)), 0, 1)   # with the skin tile's level: lighter, it read white in game light


def paint_strip(rng, body):
	"""The strip's tiles, as float RGB rows bottom-up in (STRIP, 1024, 3)."""
	strip = np.zeros((STRIP, 1024, 3), dtype=np.float32)
	tiles = {}
	gear_tiles(rng, tiles)
	eye_tiles(rng, tiles, body)
	camo_tiles(rng, tiles, body)
	# side markers (armbands, helmet band, back patch): drawn in the side's full colour over this fabric's shading (vertex blue 0)
	tiles["band"] = band_tile(rng)
	tiles["glove"] = glove_tile(rng)
	tiles["face"] = face_tile(rng)
	names = list(tiles)
	for i, n in enumerate(names):
		c, rr = i % 8, i // 8
		CELLS[n] = (c, rr)
		strip[rr * CELL:(rr + 1) * CELL, c * CELL:(c + 1) * CELL] = tiles[n]
	return strip
