"""Where things sit in the 1920x1080 frame."""
S = 1.25                      # output pixels per CSS pixel
W, H = 1500, 644              # the filmed window's content area, CSS px
PANEL_W = 400
CHROME_H = 84
OUT_W, OUT_H = 1920, 1080
WIN_X, WIN_Y = 22, 20         # top-left of the browser window in the frame
WIN_W, WIN_H = int(W * S), int((CHROME_H + H) * S)          # 1875 x 910
HOLE_X, HOLE_Y = WIN_X, WIN_Y + int(CHROME_H * S)           # the page area
HOLE_W, HOLE_H = WIN_W, int(H * S)                          # 1875 x 805
PANEL_PX = int(PANEL_W * S)                                 # 500
CAPTION_Y = WIN_Y + WIN_H                                   # captions live below the window
CAPTION_H = OUT_H - CAPTION_Y
FPS = 30
