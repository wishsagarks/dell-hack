# Sahayak browser extension

Loads the same overlay used on the practice portals into any page, so Sahayak can guide a
person through a real portal.

1. Copy the overlay: `cp ../web/overlay/sahayak.js .`
2. Set the server address in `config.js` (the GB10's LAN address if it is not this computer).
3. Chrome → `chrome://extensions` → Developer mode → **Load unpacked** → choose this folder.
4. Start a session in the operator console; the overlay pairs with the newest session.

The overlay only talks to the address in `config.js`. On a real portal Sahayak will not know
the form at first: it proposes what each box means and waits for the operator to approve once.
