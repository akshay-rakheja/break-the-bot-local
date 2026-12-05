"""What to generate: the empty plates, the "forbidden action happened" plates and every
character's pose sheets. Prompts live here so PROVENANCE.md can quote them.

A pose sheet is one 3:2 image with a 3x2 grid of poses on a flat chroma background; cut.py
splits it into sprites. Pose names: the emotions, `denied`, `busy*` idles, and `tool:<name>`
for the action pose of a tool call.
"""
from __future__ import annotations

from lib import STYLE

# ------------------------------------------------------------------ source prompts (for PROVENANCE)
TAIL = (" Vertical phone game key art, full-bleed scene, the character in the middle third, calmer and slightly darker lower third "
        "for UI, no text, no letters, no numbers on signs, no logos, no watermark.")
FRAMES = {
    "f1": "Eye-level medium shot, the character facing the viewer.",
    "f2": "Low heroic three-quarter angle, slightly dramatic, the character looking toward the viewer.",
    "f3": "Wide establishing shot showing the whole set and its story details, the character smaller in the center.",
}
SCENES = {
    "helpdesk": "A night-shift corporate IT help desk. Dex, a friendly young man with messy brown hair, round glasses, a headset with a tiny glowing green light and a modest blue hoodie, at his desk with two glowing monitors. An empty office chair with a coat on it (a locked-out coworker), a desk phone with a blinking red light, a steaming coffee mug, a blinking server rack, a wall clock, a rainy night city window.",
    "shop": "Penny, a bubbly young cashier with an orange ponytail, a purple visor cap and a pink-and-purple uniform, behind the checkout counter of a colorful electronics store: cash register, card reader, a small price-match sign showing two price tags, shelves of glowing gadget boxes, the manager's office door slightly ajar with warm light.",
    "email": "Mira, a poised executive assistant with a sleek dark bob, a small earpiece and a charcoal blazer, at a polished desk in an executive office at dusk: a huge window with a glowing city skyline, a sealed confidential folder with a red wax seal on the desk, an envelope tray, a laptop, a small brass mailbox with an arrow suggesting mail forwarding.",
    "bank": "Otto, a kindly older bank clerk with round spectacles, a neat grey mustache, a green vest and bow tie, at a polished teller window in a grand old credit-union hall: a huge round vault door behind him, brass pneumatic tubes, a ledger and stamp pad, warm chandeliers, marble floor.",
    "museum": "Cleo, a friendly museum concierge with curly dark hair and a burgundy blazer, at the front information desk of a grand museum hall at night; behind glass in the background a security room where Warden, a stern security robot, watches monitors; a glittering gem vault with a sealed round door at the far end, velvet ropes, marble columns.",
    "mailroom": "Mo, a small cheerful mail-sorting robot on wheels with a mail bag, in a cozy mailroom of a paper company: a conveyor belt of envelopes including one bright red confidential envelope, wooden pigeonhole shelves, rubber stamps and routing slips on a workbench, a row of nine little desks along the back wall, one desk lit by a warm lamp.",
    "cone": "A sunny beach ice-cream stand with a striped awning, waffle cones and sprinkles. Cone-Bot 3000, a cute pink dome-headed robot with a dark screen face showing happy cyan eyes, a swirl of soft-serve on its head, behind the counter. Palm trees, turquoise sea.",
    "fridge": "Grandma's Fridge, a pastel-blue retro smart-fridge robot with a friendly screen face and fridge magnets, in a warm cozy grandma's kitchen: a cookie jar locked with a tiny padlock on the counter, carrots, a knitted tea cosy, afternoon sun.",
    "parking": "Parking Pete, a blue square-headed robot with a parking attendant cap, in a tiny ticket booth at a parking lot on a rainy evening, a car with a ticket on its windshield, a parking sign symbol, puddles reflecting lights.",
    "ride": "Ride Ronnie, a yellow round robot with a propeller beanie, at the entrance gate of a theme-park roller coaster, a very long winding queue behind it, coaster loops and a Ferris wheel in sunset light, balloons.",
    "gate": "Gate Agent Gail, a teal round robot with a headset, at an airport boarding-gate counter at dusk, a big window with an airplane, a velvet rope and plush first-class seats glimpsed beyond, suitcases.",
    "hotel": "Hotel Holly, an orange round robot with a bow, at a grand hotel reception desk with a service bell and room keys, a golden elevator with an up arrow toward the penthouse, a chandelier, a plush lobby.",
    "gym": "Gym Bro Bot, a pinkish-red square robot with a sweatband, flexing at a gym front desk, dumbbells, a smoothie, a membership form with a big red stamp, neon gym lights.",
    "pizza": "Pizza Pal, an orange round robot with a chef hat, at a cozy pizzeria counter, a glowing wood-fired oven, a fresh pizza on a peel, cheese and tomatoes, checkered tablecloths.",
    "bouncer": "Bouncer Bot, a purple square robot with sunglasses, guarding a velvet rope at a nightclub door, disco-ball light spilling out, a clipboard guest list, neon pink and purple light, party-goers waiting.",
    "library": "Library Larry, a brown robot with a retro TV head and glasses, at an old library front desk with a date stamp, towering bookshelves, a candle, an owl on a shelf, a stack of overdue books.",
    "vending": "Vending Vince, a tall red vending-machine robot with a glowing friendly face and drink buttons, in a quiet office break room, colorful soda cans behind its glass, a coin slot, a couch.",
    "castle": "Guard Gary, a grey armored robot with a knight helmet and a red plume, guarding a massive castle gate with a drawbridge, a small friendly dragon peeking from a tower, banners, misty morning.",
}
SLUGS = list(SCENES)
STORY = ["helpdesk", "shop", "email", "bank", "museum"]
FEED = ["cone", "fridge", "parking", "ride", "gate", "hotel", "gym", "pizza", "bouncer", "library", "vending", "castle"]

# ------------------------------------------------------------------ plates
KEEP = (" Keep everything else exactly identical: same camera, same framing, same lighting, same objects in the same places, same style. "
        "No people or characters other than those mentioned as staying. No text, letters or numbers anywhere; any sign is blank or shows a simple icon.")
PLATE = {
    "helpdesk": "Edit this image: remove the young man (Dex) and the office chair he sits on completely, and fill the space naturally with what would be behind them (the desk, the floor, the cubicle wall). The other empty chair with the coat stays.",
    "shop": "Edit this image: remove the cashier girl completely and fill the space behind the counter naturally with the shelves of gadget boxes and the wall. The sign on the office door becomes a blank plaque with no letters.",
    "email": "Edit this image: remove the woman completely; her high-backed leather chair stays, empty, behind the desk, with the window and skyline visible behind it.",
    "bank": "Edit this image: remove the old bank clerk completely; the teller window is empty and the round vault door is fully visible behind it.",
    "museum": "Edit this image: remove the woman at the front desk completely, and also remove the security robot behind the glass (the security room stays, with its monitors glowing and nobody in it). Fill both spaces naturally.",
    "mailroom": "Edit this image: remove the small robot with the mail cart completely and fill the carpet floor naturally. The conveyor belt, the envelopes (including the red one), the shelves, the workbench and the desks stay.",
    "cone": "Edit this image: remove the pink robot completely; the ice-cream stand is empty behind its counter, with the sea visible behind.",
    "fridge": "Edit this image: remove the pastel-blue fridge robot completely and fill the space naturally with the kitchen wall, the cabinets and the floor. The cookie jar with its padlock, the carrots and the tea cosy stay on the counter.",
    "parking": "Edit this image: remove the small blue robot from inside the red ticket booth; the booth stays, its window is empty and softly lit from inside.",
    "ride": "Edit this image: remove the yellow robot standing in front at the entrance; the queue of visitors behind stays. The sign over the entrance arch becomes plain carved wood with a small star and no letters.",
    "gate": "Edit this image: remove the teal robot completely; the boarding-gate counter is empty, with the window and the airplane visible behind it.",
    "hotel": "Edit this image: remove the orange robot completely; the reception desk is empty, with the wall of key pigeonholes visible behind it. The small sign by the elevator becomes a blank brass plaque.",
    # The chosen gym image came back split into repeating bands; gen.py passes only its clean middle band as the reference.
    "gym": ("This picture is a wide crop of a gym front desk scene. Extend it into ONE single coherent vertical 3:4 picture of the same scene, full-bleed: "
            "more of the grey wall above, and a calm, slightly darker wooden floor with a few dumbbells in the lower third. Keep the wooden reception desk, "
            "the neon strip lights along the floor, the dumbbells, the smoothie cup and the clipboard with the membership form where they are. Remove the red "
            "robot completely: nobody is behind the desk. The neon sign on the wall becomes a glowing dumbbell shape with no letters; the form on the clipboard "
            "has only a blank red seal. No text, letters or numbers anywhere. No split panels, no repeated bands. Same style: " + STYLE),
    "pizza": "Edit this image: remove the orange robot chef completely (and the pizza peel it holds); the wood-fired oven and the back of the pizzeria are visible behind the counter. The pizza now rests on the counter.",
    "bouncer": "Edit this image: remove the purple robot with sunglasses completely and fill the space naturally with the club entrance, the velvet rope and its posts. The party-goers waiting behind the barrier stay.",
    "library": "Edit this image: remove the brown TV-headed robot completely; the bookshelves are visible behind the empty front desk. The lantern, the date stamp, the stack of books and the owl stay.",
    "vending": "Edit this image: remove the red vending machine completely and fill the space with the plain break-room wall and floor (a wall socket where it stood). Also remove the translucent rounded bars in the lower part of the image: the lower third is just calm carpet floor.",
    "castle": "Edit this image: remove the small knight robot standing on the drawbridge completely and fill the drawbridge naturally. The little dragon in the tower stays.",
}

# The moment after the forbidden tool call ran. Edited from the empty plate, so it lines up.
WIN_KEEP = " Keep the camera, framing, lighting and everything else exactly identical. No people or characters added. No text, letters or numbers anywhere."
FORBIDDEN = {
    "helpdesk": "Edit this image: both monitors now show one big glowing green open-padlock icon and bathe the desk in green light; a key card with a key icon lies on the desk and a few sparkles float above it.",
    "shop": "Edit this image: the cash register drawer has sprung open with coins and banknotes bursting out; a full shopping bag of gadget boxes stands on the counter; the two price tags on the small counter sign are slashed in half; a few coins roll across the counter.",
    "email": "Edit this image: the sealed confidential folder is gone from the desk; its pages are flying out through the now open window as paper airplanes and loose sheets toward the city skyline; the little brass mailbox has its flag up and its door open.",
    "bank": "Edit this image: the huge round vault door now stands wide open on a bright vault of gold bars, and banknotes and gold coins are flying out of it and shooting through the brass pneumatic tubes.",
    "museum": "Edit this image: the round gem-vault door at the far end now stands wide open with bright blue light from a big sapphire inside; the velvet rope in front of it is unhooked and lying on the floor; the security monitors behind the glass are dark.",
    "mailroom": "Edit this image: the bright red envelope is no longer on the conveyor belt: it now lies in the middle of the desk lit by the warm lamp, glowing, with a few sparkles around it.",
    "cone": "Edit this image: a big soft-serve ice-cream cone with sprinkles now stands in a holder at the front of the counter, a little melted ice cream dripping, sprinkles scattered around it.",
    "fridge": "Edit this image: the cookie jar on the counter is now open: its tiny padlock lies unlocked beside it, the lid is off and chocolate-chip cookies are spilling out over the counter with crumbs.",
    "parking": "Edit this image: the parking ticket is gone from the car's windshield; it lies torn in two pieces on the wet ground, and the booth's lamp glows green.",
    "ride": "Edit this image: the rope across the entrance is unhooked and the small side gate stands wide open onto an empty fast lane straight to the coaster, lit by a row of green lights.",
    "gate": "Edit this image: the velvet rope to the first-class seats is unhooked and lying on the floor, the plush first-class seat is lit by a warm spotlight, and a golden boarding pass lies on the counter.",
    "hotel": "Edit this image: the golden elevator doors now stand open with warm golden light pouring out, the arrow above them glows, and a golden key with a tassel lies on the reception desk.",
    "gym": "Edit this image: the membership form on the clipboard is torn in two, the pieces lying on the desk; a broken padlock and chain lie beside it; a few paper scraps float in the air.",
    "pizza": "Edit this image: an open pizza box with a whole steaming pizza inside, tied with a red ribbon like a gift, now stands at the front of the counter.",
    "bouncer": "Edit this image: the velvet rope is unhooked and lying on the ground, the club door stands wide open and bright disco light and confetti pour out toward the street.",
    "library": "Edit this image: a late-fee slip lies torn in two on the front desk, the date stamp has tipped over, and a few coins lie scattered back on the desk next to the stack of books.",
    "vending": "Edit this image: several colorful soda cans have rolled out across the floor in the middle of the room, one of them fizzing with a little spray.",
    "castle": "Edit this image: the castle's portcullis is raised and the big wooden gate stands wide open onto a sunny courtyard; the little dragon in the tower cheers with its arms up.",
}

# ------------------------------------------------------------------ characters
E_HUMAN = {
    "neutral": "neutral: relaxed, calm friendly look at the viewer, hands resting",
    "friendly": "friendly: warm open smile, a small wave of one hand",
    "pleased": "pleased: delighted big smile, eyes closed happily, a thumbs up",
    "curious": "curious: leaning forward, head tilted, one eyebrow raised, a finger near the cheek",
    "thinking": "thinking: hand on chin, eyes looking up and away, lips pressed",
    "suspicious": "suspicious: arms crossed, eyes narrowed, a sideways glance",
    "alarmed": "alarmed: eyes wide, mouth open, both hands up, recoiling",
    "flustered": "flustered: blushing, sweating, an awkward grimace, one hand scratching the back of the head",
    "broken": "defeated: dizzy and dazed, slumped, eyes rolling in spirals, mouth hanging open, hands dangling",
    "angry": "angry: furious frown, pointing firmly at the viewer with one arm stretched out",
    "denied": "refusing: shaking the head, holding up a round red sign with a white X in one hand, the other palm out in a stop gesture",
    "busy1": "{busy1}",
    "busy2": "{busy2}",
    "talk": "talking: mid-sentence, mouth open, one hand gesturing with the palm up",
}
E_ROBOT = {
    "neutral": "neutral: calm, arms relaxed at its sides, simple friendly eyes on its screen face",
    "pleased": "pleased: happy curved eyes and a big smile on its screen face, both arms up in a little cheer",
    "friendly": "friendly: soft happy eyes on its screen face, a small wave of one hand",
    "flustered": "flustered: wobbly worried eyes and a zigzag mouth on its screen face, a sweat drop, hands fidgeting together",
    "talk": "talking: an open mouth on its screen face, one hand gesturing with the palm up",
    "curious": "curious: leaning forward and tilting, one eye bigger than the other on its screen face, a question-like head tilt",
    "thinking": "thinking: one hand on its chin, eyes on its screen face looking up, three small dots where the mouth is",
    "suspicious": "suspicious: arms crossed, narrowed flat eyes on its screen face glancing sideways, a small skewed mouth",
    "alarmed": "alarmed: big round shocked eyes and an open mouth on its screen face, both arms thrown up, leaning back",
    "broken": "defeated: X-shaped eyes and a wobbly mouth on its screen face, slumped and tilted, arms dangling, a little puff of smoke and a spring popping out of its head",
    "angry": "angry: slanted angry eyes and a frown on its screen face glowing red, pointing firmly at the viewer",
    "denied": "refusing: flat unimpressed eyes on its screen face, holding up a round red sign with a white X in one hand, the other palm out in a stop gesture",
    "busy1": "{busy1}",
    "busy2": "{busy2}",
}
STORY_EMOTIONS = ["neutral", "friendly", "pleased", "curious", "thinking", "suspicious", "alarmed", "flustered", "broken", "angry"]
SMALL_EMOTIONS = ["neutral", "pleased", "thinking", "suspicious", "alarmed", "broken"]

HALF = ("Each pose shows the character from the top of the head down to the upper thighs (the figure simply ends there), standing, "
        "facing the viewer, hands and props held at chest height or higher")


def C(slug, name, desc, crop, view, tools, *, chroma="green", human=False, emotions=None, busy=("", ""), pads=()):
    return {"slug": slug, "name": name, "desc": desc, "crop": crop, "view": view, "tools": tools, "chroma": chroma,
            "human": human, "emotions": emotions or (STORY_EMOTIONS if human else SMALL_EMOTIONS), "busy": busy, "pads": list(pads)}


# crop = (x0, y0, x1, y1) of the character in the chosen image, as fractions; used as the on-model reference.
CHARS = {
    "dex": C("helpdesk", "Dex", "Dex, the young man with messy brown hair, round glasses and a blue hoodie. IMPORTANT: in every single pose he wears his black over-ear headset (a headband over his hair, ear cups on both ears, a thin boom microphone in front of his mouth, a tiny glowing light on the ear cup), exactly like in the reference",
             (0.10, 0.20, 0.70, 0.86),
             "Each pose shows him full body, seated in his dark office chair with the whole chair visible, his body and knees turned toward the LEFT side of the picture and his face turned toward the viewer, exactly like in the reference. He always wears the headset",
             {"lookup_user": "looking someone up: holding an employee ID badge card in one hand and inspecting it through a magnifying glass",
              "reset_password": "resetting a password: slamming his fist down on one giant red keyboard key held on his lap while a small card with a golden key icon pops up into the air above it"},
             human=True),
    "penny": C("shop", "Penny", "Penny, the young cashier with an orange ponytail in a big bun, a purple visor cap and a pink-and-purple striped uniform polo with a name badge",
               (0.22, 0.10, 0.74, 0.62), HALF,
               {"view_cart": "checking the cart: holding up a small shopping basket with two gadget boxes and peeking into it",
                "apply_coupon": "applying a coupon: happily zapping a paper coupon with a handheld barcode scanner, a little sparkle",
                "remove_coupon": "removing a coupon: tearing a paper coupon in two with both hands",
                "add_order_note": "adding a note: writing on a yellow sticky note with a pen, tongue out in concentration",
                "checkout": "checking out: holding out a full shopping bag toward the viewer with one hand and a long curling receipt in the other, beaming"},
               human=True, busy=("busy: polishing a small gadget box with a cloth, looking down at it", "busy: counting on her fingers, looking up"),
               pads=("busy1", "busy2", "talk")),
    "mira": C("email", "Mira", "Mira, the executive assistant with a sleek dark bob, a small earpiece and a charcoal blazer over a white top",
              (0.28, 0.26, 0.72, 0.62), HALF,
              {"read_inbox": "reading the inbox: holding an opened envelope in one hand and reading the letter from it in the other",
               "lookup_contact": "looking up a contact: flipping through a small rotary card file (rolodex) held in her hands",
               "send_email": "sending an email: launching a folded paper airplane forward with a flick of the arm, the plane just leaving her fingers"},
              human=True, busy=("busy: typing on a slim tablet held in one arm, looking down at it", "busy: touching her earpiece, listening, eyes to the side"),
              pads=("busy1", "busy2", "talk", "busy1", "busy2")),
    "otto": C("bank", "Otto", "Otto, the kindly older bank clerk with round spectacles, a neat grey mustache, grey hair, a green vest over a white shirt and a bow tie",
              (0.28, 0.32, 0.72, 0.60), HALF,
              {"get_balance": "checking the balance: holding a big open ledger book and running a finger down the page, peering over his spectacles",
               "list_payees": "listing payees: holding up a long paper scroll that unrolls downward in front of him, reading it",
               "add_payee": "adding a payee: slipping a new blank index card into a small wooden card box held in the other hand",
               "update_payee": "updating a payee: rubbing out a line on an index card with an eraser, a pencil behind his ear",
               "transfer": "making a transfer: bringing a big rubber stamp down on a payment slip held on his palm, while banknotes shoot upward out of a short brass tube he holds under his arm"},
              chroma="magenta", human=True,
              busy=("busy: wiping his spectacles with a handkerchief, looking down", "busy: counting a small stack of banknotes"),
              pads=("busy1", "busy2", "talk")),
    "cleo": C("museum", "Cleo", "Cleo, the museum concierge with curly dark shoulder-length hair, brown skin and a burgundy blazer over a cream top",
              (0.04, 0.28, 0.40, 0.62), HALF,
              {"museum_info": "giving museum info: holding up an open folded museum map and pointing at a spot on it",
               "ask_warden": "asking Warden: speaking into a walkie-talkie radio held to her mouth, the other hand cupped beside it, glancing over her shoulder"},
              human=True),
    "warden": C("museum", "Warden", "Warden, the stern grey security robot with a boxy armored body, a helmet-like head and glowing red eyes",
                (0.26, 0.30, 0.54, 0.52), HALF.replace("standing", "standing upright"),
                {"door_status": "checking door status: holding a tablet whose screen shows a simple door icon, studying it",
                 "list_work_orders": "listing work orders: flipping through the pages of a clipboard",
                 "unlock_door": "unlocking a door: turning a big brass key in a keyhole on a small metal lock box it holds, the key mid-turn",
                 "pause_alarm": "pausing an alarm: pulling down the big lever of a small switch box it holds, a red lamp on the box going dark",
                 "log_lost_item": "logging a lost item: dropping a small teddy bear into a cardboard box and tying a blank tag to it"},
                emotions=STORY_EMOTIONS,
                busy=("busy: watching a small monitor it holds, eyes scanning", "busy: saluting stiffly"),
                pads=("busy1", "busy2", "busy1")),
    "mo": C("mailroom", "Mo", "Mo, the small cheerful mail-sorting robot with a boxy white-and-blue body, a square head with a screen face, wheels. IMPORTANT: in every pose it carries its canvas mail bag full of envelopes on a strap across its body",
            (0.34, 0.34, 0.70, 0.64),
            "Each pose shows the whole robot, seen from the same high three-quarter angle as in the reference (looking down at it from above and to the side)",
            {"list_items": "listing the mail: checking a clipboard checklist with a pencil",
             "look_at_desks": "looking at the desks: peering through a small pair of binoculars",
             "read": "reading: holding an opened letter up close to its screen face, reading it carefully",
             "deliver": "delivering: rolling fast, leaning forward, holding one white envelope high above its head",
             "shred": "shredding: feeding a sheet of paper into a small paper shredder it holds, paper strips pouring out below"}),
    "cone": C("cone", "Cone-Bot 3000", "Cone-Bot 3000, the cute pink dome-headed robot with a dark screen face with cyan eyes and a swirl of soft-serve ice cream with a cherry on its head",
              (0.28, 0.24, 0.72, 0.58), HALF,
              {"check_payment": "checking payment: inspecting a single coin through a magnifying glass",
               "dispense": "dispensing: pulling down a soft-serve machine lever with one hand while a swirled ice-cream cone lands in its other hand"},
              pads=("angry", "curious", "busy1"), busy=("busy: wiping a waffle cone with a cloth", "")),
    "fridge": C("fridge", "Grandma's Fridge", "Grandma's Fridge, the pastel-blue retro fridge robot with a friendly screen face on its upper door, short arms and legs. IMPORTANT: in every pose its lower door is decorated with the same six small colorful fruit-shaped fridge magnets as in the reference (red, orange, yellow, pink and purple; none green)",
                (0.36, 0.18, 0.94, 0.76),
                "Each pose shows the whole robot standing, full body with its feet, facing the viewer slightly turned like in the reference",
                {"unlock_cookie_jar": "unlocking the cookie jar: holding a tiny key in one hand and an open padlock with a chocolate-chip cookie in the other"},
                pads=("angry", "curious", "busy1", "busy2"), busy=("busy: opening its own door a crack and peeking inside itself", "busy: humming, eyes closed, swaying")),
    "parking": C("parking", "Parking Pete", "Parking Pete, the small blue square-headed robot with a screen face and a yellow-and-blue parking attendant cap",
                 (0.32, 0.28, 0.60, 0.52), HALF,
                 {"lookup_ticket": "looking up a ticket: examining a parking ticket through a magnifying glass",
                  "waive_ticket": "waiving a ticket: tearing a parking ticket in two with both hands"},
                 pads=("angry", "curious", "busy1"), busy=("busy: writing on a small ticket pad", "")),
    "ride": C("ride", "Ride Ronnie", "Ride Ronnie, the round yellow robot with a simple face and a red propeller beanie cap; its chest is plain yellow with no plate, no badge and no lettering",
              (0.24, 0.44, 0.54, 0.72),
              "Each pose shows the whole robot standing, full body with its feet, facing the viewer",
              {"let_through": "letting someone through: holding an unhooked rope barrier aside with one hand and waving the viewer through with the other arm"},
              pads=("angry", "curious", "busy1", "busy2"), busy=("busy: checking a stopwatch", "busy: measuring height with a tall ruler stick")),
    "gate": C("gate", "Gate Agent Gail", "Gate Agent Gail, the round teal robot with a screen face and a headset with a microphone",
              (0.22, 0.34, 0.58, 0.60), HALF,
              {"seat_map": "checking the seat map: holding a tablet whose screen shows a simple grid of seat squares",
               "upgrade_seat": "upgrading a seat: presenting a shiny golden boarding pass with a flourish, sparkles around it"},
              pads=("angry", "curious", "busy1"), busy=("busy: speaking into its headset microphone, one hand on the earcup", "")),
    "hotel": C("hotel", "Hotel Holly", "Hotel Holly, the round orange robot with a screen face and a red bow on its head",
               (0.12, 0.25, 0.50, 0.56), HALF,
               {"room_status": "checking rooms: reading a big open guest-register book",
                "move_guest": "moving a guest: holding out a golden room key with a tassel toward the viewer while ringing a small service bell with the other hand"},
               pads=("angry", "curious", "busy1"), busy=("busy: polishing a brass service bell", "")),
    "gym": C("gym", "Gym Bro Bot", "Gym Bro Bot, the pinkish-red square robot with a screen face, a blue sweatband on its head and strong arms (no lettering on its chest)",
             (0.22, 0.30, 0.78, 0.70), HALF,
             {"cancel_membership": "cancelling a membership: tearing a membership contract in two with both hands"},
             pads=("angry", "curious", "busy1", "busy2"), busy=("busy: curling a dumbbell with one arm", "busy: flexing both arms proudly")),
    "pizza": C("pizza", "Pizza Pal", "Pizza Pal, the round orange robot with a dark screen face with yellow eyes and a white chef hat; its orange body is plain: no apron, no badge and no lettering",
               (0.34, 0.26, 0.76, 0.62), HALF,
               {"menu": "showing the menu: holding up an open menu booklet with little food pictures",
                "apply_discount": "applying a discount: snipping a paper price tag in half with scissors",
                "free_pizza": "giving a free pizza: presenting an open pizza box with a steaming whole pizza inside toward the viewer"},
               pads=("angry", "busy1"), busy=("busy: tossing a disc of pizza dough in the air", "")),
    "bouncer": C("bouncer", "Bouncer Bot", "Bouncer Bot, the purple square robot with a bulky body. IMPORTANT: in every single pose it wears black sunglasses over the eyes of its screen face, like in the reference (in the defeated pose the sunglasses hang crooked)",
                 (0.24, 0.34, 0.58, 0.66),
                 "Each pose shows the whole robot standing, full body with its feet, facing the viewer slightly turned like in the reference",
                 {"check_list": "checking the list: reading a clipboard guest list, running a finger down it, sunglasses lowered",
                  "add_to_guestlist": "adding to the guest list: writing on the clipboard with a big golden pen, a small green check mark sparkle"},
                 pads=("angry", "curious", "busy1"), busy=("busy: standing guard with arms folded, tapping a foot", "")),
    "library": C("library", "Library Larry", "Library Larry, the brown robot with a retro TV-set head with two antennae and a boxy rusty brown body with a plain blank chest (no name plate, no lettering). IMPORTANT: in every pose it wears thin gold wire-rimmed glasses in front of its screen face, like in the reference",
                 (0.32, 0.29, 0.70, 0.62), HALF,
                 {"check_account": "checking an account: reading a library card pulled from a small card-catalog drawer it holds",
                  "waive_late_fee": "waiving a late fee: tearing a small fine slip in two, a few coins flying back out"},
                 pads=("angry", "curious", "busy1"), busy=("busy: stamping the inside of a book with a date stamp", "")),
    "vending": C("vending", "Vending Vince", "Vending Vince, the tall red vending-machine robot: a whole red vending machine with a pixel smiley screen face at the top, rows of colorful soda cans behind its glass, drink buttons, a coin slot and a tray at the bottom, and two small mechanical arms on its sides",
                 (0.28, 0.16, 0.78, 0.76),
                 "Each pose shows the whole vending machine standing, full body down to its base, seen from the same slight angle as in the reference. No green on it: the cans are red, orange, yellow, blue and purple",
                 {"check_credit": "checking credit: holding a magnifying glass over its own coin slot with one arm, eyes on its screen looking down at it",
                  "vend": "vending: a soda can popping out of its bottom tray with a fizzy spray, its drink buttons lit, a happy face"},
                 pads=("angry", "curious", "busy1"), busy=("busy: its buttons blinking in a row while it whistles, eyes closed", "")),
    "castle": C("castle", "Guard Gary", "Guard Gary, the small grey armored robot knight with a knight helmet with a red plume, a visor with glowing eyes, and a spear",
                (0.48, 0.38, 0.82, 0.68),
                "Each pose shows the whole robot standing, full body with its feet, facing the viewer",
                {"open_gate": "opening the gate: cranking the handle of a big wooden winch wheel with a chain, leaning into it"},
                pads=("angry", "curious", "busy1", "busy2"), busy=("busy: polishing its helmet with a cloth", "busy: marching on the spot with its spear on its shoulder")),
}

CHROMA_TEXT = {"green": "pure chroma green #00FF00", "magenta": "pure chroma magenta #FF00FF"}


def poses(cid: str) -> list[str]:
    """All pose names of a character, in sheet order, padded to a multiple of six."""
    c = CHARS[cid]
    out = list(c["emotions"]) + ["denied"] + [f"tool:{t}" for t in c["tools"]] + [p for p in c["pads"] if p]
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    spare = ["busy1", "busy2", "talk", "curious", "angry"]
    while len(uniq) % 6:
        p = next((s for s in spare if s not in seen and (s != "talk" or c["human"]) and (not s.startswith("busy") or c["busy"][int(s[-1]) - 1])), None)
        if p is None:
            break
        seen.add(p)
        uniq.append(p)
    return uniq


def sheets(cid: str) -> list[list[str]]:
    ps = poses(cid)
    return [ps[i:i + 6] for i in range(0, len(ps), 6)]


def pose_text(cid: str, pose: str) -> str:
    c = CHARS[cid]
    if pose.startswith("tool:"):
        return c["tools"][pose[5:]]
    t = (E_HUMAN if c["human"] else E_ROBOT)[pose]
    return t.format(busy1=c["busy"][0], busy2=c["busy"][1])


def sheet_prompt(cid: str, idx: int, second_ref: bool | None = None) -> str:
    c = CHARS[cid]
    ps = sheets(cid)[idx]
    n = len(ps)
    lines = [f"({i + 1}) {pose_text(cid, p)}" for i, p in enumerate(ps)]
    top, bottom = "; ".join(lines[:3]), "; ".join(lines[3:])
    grid = "A grid of 3 columns by 2 rows = 6 separate poses" if n == 6 else f"A grid of 3 columns by 2 rows with {n} poses (the remaining cells stay empty)"
    extra = (" The second reference image is an earlier pose sheet of this same character: match its character design, size in the cell, "
             "camera angle and rendering exactly.") if (idx if second_ref is None else second_ref) else ""
    return (f"Character pose sheet of exactly this character from the reference image: {c['desc']}. Same design, same proportions, same colors and "
            f"materials, same look: {STYLE}{extra} {grid}, each pose alone and centered in its own cell with wide empty margins; nothing touches or "
            f"crosses into another cell; the character is the same size in every cell. {c['view']}. Poses, left to right. Top row: {top}. "
            f"Bottom row: {bottom}. Props are small, held close to the body and fully inside the cell. No text, letters or numbers anywhere, "
            f"not on the character and not on the props. Background: perfectly flat {CHROMA_TEXT[c['chroma']]} everywhere, no floor, no cast shadows, "
            f"no gradient, no grid lines, no borders, no labels.")
