"""R59 part D: the customer's restaurant > dish > cart screens at the current font scale, without deep links (a link into a
running release build while it renders crashed it under load). Signed in already (r58_customer.py --sign-in).

    python tools/mobile/r59d_cust_flow.py -s <serial> --device pixel7 --font 2.0 --out <dir>
"""
import argparse
import time

import r58_matrix as m

PKG = "com.bhojango.app"
p = argparse.ArgumentParser()
p.add_argument("-s", required=True)
p.add_argument("--device", default="dev")
p.add_argument("--font", default="1.0")
p.add_argument("--market", default="us")
p.add_argument("--lang", default="en")
p.add_argument("--out", required=True)
a = p.parse_args()
S = a.s


def shot(screen):
    class A:
        s, app, device, font, market, lang, out = S, "customer", a.device, a.font, a.market, a.lang, a.out
    A.screen = screen
    m.cmd_shot(A)


def scroll_to(rid, tries=14):
    for _ in range(tries):
        if m.find(m.dump(S), rid=rid) is not None:
            return True
        m.swipe_up(S, .4)
        time.sleep(.8)
    return False


m.sh(S, f"am force-stop {PKG}")
m.sh(S, f"am start -n {PKG}/.MainActivity")
m.wait_for(S, rid="^home$", seconds=90)
time.sleep(4)
if scroll_to("kitchen-card-") and m.tap(S, rid="kitchen-card-", wait=3):
    time.sleep(5)
    shot("restaurant")
    if scroll_to(r"^dish-[0-9a-f-]{8,}$") and m.tap(S, rid=r"^dish-[0-9a-f-]{8,}$", wait=3):
        time.sleep(4)
        shot("item")
        if scroll_to("^add-to-bag$") and m.tap(S, rid="^add-to-bag$", wait=3):
            time.sleep(3)
            if m.tap(S, rid="^view-bag$", wait=6) or m.tap(S, rid="^bag-pill$", wait=3):
                time.sleep(5)
            else:
                m.sh(S, 'am start -a android.intent.action.VIEW -d "bhojango:///bag" ' + PKG)
                time.sleep(6)
            shot("bag")
            for i in range(3):  # the pay bar and the bottom of the cart
                m.swipe_up(S, .5)
                time.sleep(1)
            shot("bag-bottom")
print("FLOW_DONE")
