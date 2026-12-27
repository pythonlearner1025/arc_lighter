// Final version: cell="v5" with p5_v6 and p5_v7 on. The three export commands are in docs/BUILD.md. The other options below are earlier layouts.
// Case for a Zippo 65828 arc insert + Adafruit ESP32 Feather V2 + a 10440 cell.  (v2)
// Zippo-style: the electronics sit under the insert, so the case gets longer, not wider.
// Three printed parts: body, lid, and a sled that carries the Feather, the cell and the wiring.
// The sled is loaded on the bench, slides into the body from the top, and the insert stands on it.
// The cell goes in and out through a window in the left side, with fingers: it is the off switch.
// One piece of 1.75 mm filament through the back wall locks the sled down.
// All sizes in mm. Change the "Measure your insert" numbers, then export:
//   openscad -D 'part="body"'  -o case_body.stl arc_case.scad
//   openscad -D 'part="lid"'   -o case_lid.stl  arc_case.scad
//   openscad -D 'part="sled"'  -o case_sled.stl arc_case.scad
//   openscad -D 'part="test"'  -o fit_test.stl  arc_case.scad
// Add  -D 'cell="stock"'  for the version that keeps the original battery inside the insert (no cell bay, no window).
// Add  -D 'cell="pouch"'  for the version with a 1S LiPo pouch cell (902030) in the bay, beside the Feather (no window, no contacts).
// Add  -D 'cell="v5"'  for the narrow layout: no side bay, the Feather lies flat, the LiPo sits in the insert frame with its taped end over the ESP32 module.
//   v5 export (change the p5_ numbers first, below):
//     for p in body lid sled test; do openscad -D 'cell="v5"' -D "part=\"$p\"" -o print/case_${p}_v5.stl arc_case.scad; done   (the test part is named fit_test_v5.stl)
// Wire lengths are printed in the console (look for WIRE).

/* [v5 fine-tune values: change these, then re-export (cell="v5" only)] */
// Marked "photo": scaled from the builder's photos (Feather 50.8 x 22.86 as the ruler), good to about 1.5 mm. No caliper numbers yet.
p5_t       = 9.5;    // pouch thickness at the foil body, the fattest point (label 9; the 0.5 is slack)
p5_w       = 20.5;   // pouch width (photo 18.5 to 20.5)
p5_foil_l  = 23.0;   // foil body length (photo 19 to 24). 23.6 is the most the stack allows (see the POUCH echo)
p5_tape_l  = 7.0;    // taped protection-board end (photo 6 to 7.5), points to the USB end, lies over the ESP32 module
p5_tape_t  = 4.5;    // thickness of that taped end (guess)
p5_clr     = 0.5;    // air on every side of the pouch (it swells a little)
p5_shift   = 4.0;    // the Feather moves this far toward the USB end, so the case is this much taller
p5_extra_h = 0.0;    // any extra height you want on top of that
p5_top_w   = 15.1;   // top of the foil above the frame's bottom face (the coil block starts at 15.6)
p5_u       = 15.25;  // the pouch centre, along the insert (from its lever end). 15.25 is the most a 20.5 wide pouch can have before it covers the wires' exit; photo 12 reads about 19
p5_edge    = 0.1;    // air between the Feather's long edge and the sled's right edge (the Feather hugs the right wall, as in the photo)
p5_fit     = 0.3;    // air each side of the chrome flange (width)
p5_v6      = false;  // v6: lidless body, the flange pocket thinned on both sides, the insert centred, full rails at both ends (cell="v5")
p6_wall    = 1.2;    // v6: both walls at the flange pocket
p6_fit     = 0.6;    // v6: air each side of the chrome flange (1.2 wall + 0.6 + 36.4 flange + 0.6 + 1.2 wall = 40.0)
p6_relief  = 0.4;    // v6: the body's inner wall is cut this deep behind each rail (the wall keeps 1.4), so the rail webs stay thick
p5_v7      = false;  // v7 (needs p5_v6): collar over the plate gap, screw in the frame's lever-side end, no lock pin, insert seat raised
p7_extra_h = 3.0;    // v7: the insert seat is this much higher (the pouch and wires get the room)
p7_collar_h = 2.6;   // v7: collar height above the body's top. The outer slope is at most 2.54 mm sideways, so 2.6 gives 44 degrees or steeper
p7_top_gap = 0.1;    // v7: air between the collar's top and the plate's underside
p7_top_in  = 0.1;    // v7: the collar's top edge stops this far inside the plate's outline, at the front and back
p7_top_in_x = 0.0;   // v7: ... and this far at the two ends (0: flush with the plate, a 0.4 wall)
p7_feather_lobe = false;   // v7: a notch for the Feather's board edge (not needed: the Feather is not on the sled yet and can shift)
p7_open    = 0.4;    // v7: air each side between the white frame and the collar's opening
p7_lip_d   = 4.0;    // v7: the collar's lip goes this far down into the case mouth
p7_lip_air = 0.15;   // v7: air between the lip and the mouth wall
p7_bump_h  = 0.3;    // v7: bump height on the lip (0.15 of it is the press fit; the rest sits in the groove)
p7_bump_l  = 8.0;    // v7: bump length along the long side
p7_bump_z  = 2.0;    // v7: the bumps sit this far below the body's top
p7_lobe_x1 = 31.2;   // v7: the collar's front lobe (pouch, wires) ends here
p7_lobe_x0 = 35.0;   // v7: the back-right lobe (Feather board edge) starts here
p7_plate_d = 11.66;  // v7: the chrome plate's depth
p7_plate_sag = 0.85; // v7: the plate's width is 36.4 at the centre and 36.4 - 2 x this near the faces (34.7)
p7_scr_drop = 14.34; // v7: screw hole centre below the plate's underside
p7_groove_dn = 0;    // v7: the rail grooves in the case walls start this much lower. The short sled (p5_shift = 1.4) needs 3.0
p7_screw   = false;  // v7: screw hole in the case body (false: no screw, the parts are glued)
p7_hole_w  = 3.2;    // v7: case hole, along the depth
p7_hole_h  = 2.2;    // v7: case hole, tall
p5_rails   = true;   // the sled's two frame rails (false: the old 6 mm lips and one rib)
p5_rail_cf = 0.25;   // air between the white frame and a rail
p5_rail_cb = 0.2;    // air between a rail and the body wall
p5_rail_web = 0.42;  // thinnest rail wall (one full 0.4 mm nozzle line); thinner parts are left out
p5_hook_h  = 7.0;    // the left front hook: it hangs from the roof like a rib, so it stays short
p5_rail_in = 3.5;    // a rail reaches this far in from the frame's end tip
p5_left_wall = 1.2;  // the hinge-side wall, thinned to this where the flange sits (the far wall keeps 1.8: it carries the lid latch)
p5_stub    = 4.5;    // the lighter board's micro-USB socket hangs this far below the frame (photo 4 to 5)
p5_foil_gap = 0.5;   // wanted air between the foil's lower edge and the Feather's top edge

/* [Measure your insert (steel can, top part on)] */
ins_w   = 36.4;  // A: can width, across the wide face (36.36 at the centre line, 34.68 near the faces: the end walls bulge)
ins_d   = 12.0;  // B: can thickness (11.5 to 12.0 measured)
ins_h   = 30.62; // C: can height, bottom to the seam under the top plate (measured)
top_h   = 21.5;  // D: from that seam to the top of the chimney (measured)
sweep_m  = 0.5;   // pouch: air between the chrome box's top far corner and the lid's far wall, over the whole 0 to 115 degree opening sweep
latch_h  = 0.35;  // lid latch: the bump on the lid's far wall sticks out this far ...
latch_l  = 3.0;   // ... is this long (along the depth) ...
latch_w  = 1.5;   // ... and this tall. The ridge on the body fin is also this tall.
ridge_h  = 0.35;  // the ridge on the body's fin sticks out this far. The click depth is latch_h + ridge_h - latch_c = 0.3 mm
latch_t  = 0.6;   // fin thickness (the spring part)
latch_c  = 0.4;   // gap between the fin and the outer face of the lid's slot. The lid wall keeps wall - latch_t - latch_c = 0.8 mm of skin outside it
latch_fh = 5.4;   // fin height above the seam
latch_z  = 4.4;   // height of the ridge centre above the seam (the spring length, see the force estimate)
latch_on = true;
body_lid = true;   // false: a body with no lid parts (no hinge lugs, latch fins, hinge hole or thumb scoop); the inside, outer size, lock pin hole and screw slots stay the same
top_fit = 1.0;   // pouch: clearance on each side of the chrome top box, in the body rim and the lid. Generous, so a wrong frame-to-box offset cannot block the fit. The white frame's pocket (ins_fit) alone locates the insert.
top_wall_min = 1.2;   // the chrome pocket thins the front and back walls locally, down to this, so the case does not grow
ins_fit = 0.4;   // clearance on each side of the can (print error, caliper error, can thickness varies by 0.5)
ins_zfit = 0.5;  // extra height under the lid, so it closes even if the can is 0.3 mm taller than measured

/* [Adafruit ESP32 Feather V2] */
f_w    = 22.86;  // board width
f_l    = 50.8;   // board length, without the USB-C overhang
f_pcb  = 1.6;    // board thickness
f_comp = 5.6;    // tallest part on the top side
f_usb  = 1.5;    // USB-C socket overhang past the board end
f_back = 4.1;    // room behind the board for wires and the sled's back plate
ant_gap = 5.0;   // board top (antenna end) to the insert's steel bottom
f_hole = 2.54;   // mounting holes: this far in from the end and the sides
peg_d  = 2.3;    // sled pegs through the 2.5 mm mounting holes
usb_port = [13.0, 7.5];  // 10440 and stock versions: floor opening for the USB-C plug's plastic grip
// pouch version: the receptacle's metal shell pokes into the floor opening and the opening hugs it
usb_w   = 8.94;   // standard USB-C receptacle shell: width ...
usb_h   = 3.26;   // ... and height. Measure the real port and change these two if they differ.
usb_fit = 0.50;   // clearance per side between the shell and the opening (was 0.10: the printed port got stuck)
usb_cin = 0.8;    // lead-in slope at the inside of the opening, so the port finds its way
usb_cout = 0.4;   // slope at the outside: the first layers spread and make the opening smaller there
usb_rec = 0.2;    // the shell's front face sits this far above the case's outer bottom face (at most 0.3). A plug's metal part (8.25 x 2.4, about 6.5 mm long) seats fully; its moulded body (12.5 x 7.0) rests on the flat bottom, so no counterbore is needed.

/* [Battery] */
cell = "10440";   // [10440: a 10440 cell in a bay in the case, pouch: a 1S LiPo pouch cell in the bay, v5: narrow layout, pouch in the insert frame, stock: the original pouch cell stays inside the insert]

/* [Bare insert frame, for cell="pouch": the steel can is gone, the white frame goes straight into the case] */
// Measured with calipers: frame_t, fw_face, fw_mid, frame_h, top_h. Marked "estimate": the builder still has to confirm them.
frame_t  = 9.4;    // frame thickness
fw_face  = 32.72;  // frame width at the two faces
fw_mid   = 34.8;   // frame width at mid-thickness (the narrow end walls bulge outward as circular arcs)
frame_h  = 26.3;   // height of the white frame
// The whole chrome top (flange, chimney, lever) is one box: top_w x top_d x top_h, standing on the frame (top_h is the measured 21.5, flange underside to chimney top).
top_w    = 36.4;   // measured: the chrome top's maximum width
top_d    = 11.66;  // measured: its maximum depth
plate_gap = 0.0;   // estimate: gap between the frame's top and the box
rim_h    = 3.0;    // the body wall rises this far above the frame's top, so the screw hole and its flat spot have wall above them
fpin_end = 0;      // (computed below: fr_sag + fpin_flat, from the end of the bulge)
fpin_z   = 25.0;   // screw hole centre: this far above the frame's bottom
scr_hole_d = 2.2;  // the case hole is a horizontal slot: this tall ... (small self-tapping screw: core about 1.38, thread about 2.0, estimates)
scr_slot_w = 3.4;  // ... and this wide
scr_head_d = 3.4;  // optional counterbore for the screw head (head about 3.0: estimate)
scr_cb     = 0.6;  // its depth. Set 0 for no counterbore
scr_wall   = 1.5;  // the case wall is thinned to this at the screw
scr_len    = 4.17; // screw length, only used for the reach echo and the check
scr_side   = "back"; // which wall carries the screw: "back" (+y) or "front" (y = 0). The face with the hole in images/5.jpg looks toward the back when the lever is on the left
// (the second pin that the builder mentioned: nothing is modelled for it)
wex_c    = 8.0;    // estimate: the wires leave the frame's bottom face centred this far from the hole-side end ...
wex_w    = 10.0;   // estimate: ... over this width (the photo shows about 3 to 13 mm from that end)
pk_wall  = 1.2;    // thickness of the curved walls that hold the frame's ends
top_off_x = 0;     // chrome box centre minus frame centre, along the width (default: centred)
top_off_y = 0;     // chrome box centre minus frame centre, along the depth. Negative moves the frame toward the back wall (more screw reach, see the SCREW echo)
stub_w   = 4.5;    // estimate: the metal pin stub under the frame sits within this far of the hole-side end ...
stub_relief = 2.5; // ... and sticks out up to 2 mm; the sled roof is cut away at least this deep there
fpin_flat = 7.4;   // screw hole centre: distance from the end edge of the flat face (the flat face is fw_face wide; the bulge adds fr_sag past it)

/* [LiPo pouch cell, for cell="pouch" (902030: about 9 x 20 x 30 body plus protection board)] */
// Measure the real cell with calipers (over the Kapton and the foam). The defaults already hold about 0.5 mm of slack.
pouch_t   = 9.5;   // thickness, the fattest point
pouch_w   = 20.5;  // width
pouch_l   = 37.5;  // length, foil body + protection board, measured to the end of the board
pouch_foil_l = 31.0; // length of the foil body only (the rest is the protection board)
pouch_clr = 0.5;   // extra room on every side, added to the numbers above (the pouch swells a little, and gets a Kapton wrap)
pouch_lane = 1.5;  // lead lane between the cell and the divider
pouch_gap  = 2.5;  // room above the protection board for the leads to turn
ant_clear  = 10.0; // the foil must stay this far from the Feather's antenna end
/* [10440 cell and its contacts] */
cell_d   = 10.1;  // cell diameter (Vapcell INR10440)
cell_l   = 43.0;  // cell length
cell_dmax = 10.4; // the bay takes cells up to this diameter ...
cell_lmax = 44.5; // ... and this length
cell_wrap = 0.3;  // Kapton wrap
con_w    = 9.5;   // contact base, square (Keystone 5226 plate / 5204 spring, assumed)
con_t    = 0.4;   // contact base thickness
btn_h    = 0.6;   // + button height above its base
spr_free = 7.0;   // spring free length (assumed)
spr_min  = 2.0;   // spring fully compressed
cell_in  = 0.6;   // the cell reaches this far into the left wall, so a fingertip can get at it
tuck     = 1.2;   // the wall covers this much of the cell's bottom end, so it cannot roll out
lock_d   = 1.85;  // hole for the sled's lock pin (1.75 mm filament), through the back wall
seat     = 0.4;   // the contact bases sit this deep in the bay's end walls

/* [Wiring] */
// Wire hole in the can's bottom, measured from the can's LEFT (lever / hinge) end. The USB port is at the other end.
hole_x = 25.9;        // 10440 version: 9.5 mm in from the USB end, under the empty battery pocket
hole_d = 3.5;         // 10440 version: drill 3.5 mm (a 9/64 in bit is fine)
hole_x_stock = 28.2;  // original-battery version: 7.2 mm in from the USB end; the hole swallows the small charge-light hole
hole_d_stock = 3.0;   // original-battery version: five thin wires, 3 mm is enough
slack  = 15;          // spare length added to every wire
drive1_leg = 6;       // the chip leg you found for drive pad 1 (step 3). 5, 6 and 3 are only an example
drive2_leg = 5;       // drive pad 2 (step 3)
lever_leg  = 7;       // lever pad (step 4)

/* [Optional 100 uF capacitor, 5 x 11 mm, on the chip side] */
cap_d = 5.0;
cap_h = 11.0;

/* [Case] */
wall     = 1.8;
floor_t  = 1.6;
top_t    = 1.6;
headroom = 1.5;   // above the chimney
rv       = 3.0;   // vertical edge radius
rb       = 1.0;   // bottom edge radius
rt       = 1.4;   // lid top edge radius (keep under rv/2)
seam     = 0.5;   // chamfer either side of the seam
pin_d    = 1.80;  // hinge pin hole: snug on 1.75 mm filament, so the lid stays put
rk       = 2.8;   // knuckle radius
kgap     = 0.4;   // gap between knuckles
hclear   = 0.4;   // clearance around knuckles
sl_fit   = 0.3;   // sled to body clearance, each side
sl_t     = 1.2;   // sled back plate
sl_wall  = 1.2;   // sled walls

/* [Output] */
part = "assembly"; // [body, lid, sled, test, assembly, open, exploded]
lid_angle = 115;
wfn = 10;          // facets on wire tubes

$fn = 64;

// ---------- derived ----------
stock = cell == "stock";
hd = stock ? hole_d_stock : hole_d;
c10   = cell == "10440";
v5 = cell == "v5";
pouch = cell == "pouch" || v5;
// The sled sets the case size when the cell is a pouch: its depth and width follow the sled, not only the insert.
bay_w = v5 ? 0 : pouch ? pouch_w + 2*pouch_clr + pouch_lane - sl_fit : cell_dmax + cell_wrap + 0.2;
fx1_p = (wall + sl_fit) + bay_w + sl_wall + 0.25 + f_w;       // right edge of the Feather, pouch version
fr_sag = (fw_mid - fw_face)/2;                                  // pouch: the frame's end arcs
fr_R   = ((frame_t/2)*(frame_t/2) + fr_sag*fr_sag)/(2*fr_sag);
fu0 = (top_w - fw_mid)/2 - top_off_x;  fu1 = fu0 + fw_mid;                // the frame in insert coordinates, centred under the flange
hole_u_p = fu1 - wex_c;                                         // the wires' exit, in insert coordinates
v6 = v5 && p5_v6;
v7 = v6 && p5_v7;
ix0_p = v6 ? p6_wall + p6_fit : v5 ? p5_left_wall + p5_fit : fx1_p - f_w + 13.6 - fu1 + wex_c;                      // the wires' exit sits 13.6 right of the Feather's left edge, as the can hole did in the bay versions
D_in = max(pouch ? top_d + 2*ins_fit : ins_d + 2*ins_fit, f_comp + f_pcb + f_back + 0.6, pouch ? (v5 ? p5_t + 2*p5_clr + sl_t + sl_fit + 0.15 : pouch_t + 2*pouch_clr + 1.35 + sl_fit) : 0);
px = v5 ? -1.7 : -1.2;   // hinge axis x. v5: 0.5 further out, so the knuckle ring (radius 2.8) stays clear of the chrome flange (it reaches x = 1.1)
sweep_x = px + sqrt((ix0_p + top_w - px)*(ix0_p + top_w - px) + (top_h - rim_h)*(top_h - rim_h)) + sweep_m;   // the far wall's inner face must lie beyond the chrome box's top far corner as it swings
v5_pocket = wall - (v6 ? p6_wall : p5_left_wall);   // v5: how far the hinge-side wall is thinned at the flange
W_in = v6 ? top_w + 2*p6_fit - 2*v5_pocket : v5 ? top_w + 2*p5_fit - v5_pocket : pouch ? max(sweep_x - wall, top_w + 2*top_fit, fx1_p + 0.3 + sl_fit - wall, ix0_p + top_w + top_fit - wall, ix0_p + fu1 + ins_fit + pk_wall + sl_fit - wall) : ins_w + 2*ins_fit;
D    = D_in + 2*wall;
top_ey = pouch ? max(0, min((top_d + 2*top_fit - D_in)/2, wall - top_wall_min)) : 0;   // how far the chrome pocket reaches into each of the front and back walls
top_fit_y = pouch ? (D_in + 2*top_ey - top_d)/2 : 0;                                  // the clearance that results on each side in depth
W    = W_in + 2*wall;
scr_sgn = scr_side == "front" ? -1 : 1;
// pouch: the frame sits ins_fit from the wall that carries the screw, so the screw reaches it through a thin wall. The flange stays centred.
fv_c = pouch ? top_d/2 - top_off_y : top_d/2;   // frame centre, insert coordinates
fy   = pouch ? fv_c - top_d/2 : 0;
scr_u = fu1 - fr_sag - fpin_flat;                                  // the screw's position along the frame (insert coordinates)
scr_gap = D_in/2 - frame_t/2 - scr_sgn*(-top_off_y);               // air between the frame and the wall with the screw                                // internals move with the frame

// sled: left to right = cell bay, divider, Feather
sx0 = wall + sl_fit;  sx1 = W - wall - sl_fit;
sy0 = wall + sl_fit;  sy1 = D - wall - 0.15;  spy = sy1 - sl_t;   // spy = front face of the back plate
sz0 = floor_t + 0.1;
dv0 = sx0 + bay_w;  dv1 = dv0 + sl_wall;                           // divider
cr = (cell_dmax + cell_wrap)/2;
cx = wall - cell_in + cr;  cy = spy - 0.1 - cr;                    // cell axis
pcx = max(cx, sx0 + 0.2 + con_w/2);                                // contacts sit as far left as the sled allows

fx0 = v5 ? sx1 - p5_edge - f_w : dv1 + 0.25;  fx1 = fx0 + f_w;  fxc = (fx0 + fx1)/2;
fy_front = v5 ? spy - f_pcb : wall + 0.6 + f_comp;       // board's part side faces the front. v5: the board lies flat on the sled's back plate
fy_back  = fy_front + f_pcb;
fz0 = pouch ? usb_rec + f_usb : floor_t + f_usb;  fz1 = fz0 + f_l;   // pouch: the board sits low, so the shell reaches down through the floor to the outer face
usb_y = fy_front - 1.6;

ix0 = pouch ? ix0_p : wall + ins_fit;  iy0 = pouch ? wall + (D_in - top_d)/2 : wall + ins_fit;   // pouch: the insert sits against the right wall, over the Feather
z_shelf = fz1 + ant_gap + (v5 ? p5_shift + (v7 ? p7_extra_h : p5_extra_h) : 0);              // the insert stands here, on the sled
ins_top_z = pouch ? frame_h + plate_gap : ins_h;   // height of the top plate's underside above the sled roof (insert coordinates)
Hb = v7 ? z_shelf + frame_h - p7_collar_h : pouch ? z_shelf + ins_top_z + rim_h : z_shelf + ins_h;   // body height = the seam. Pouch: the rim is rim_h above the frame's top
Lh = (z_shelf + ins_top_z + top_h + headroom + ins_zfit + top_t) - Hb;
H  = Hb + Lh;

pz = Hb;                  // hinge axis, along Y (px is set above W_in)
kseg = (D - 2*kgap)/3;
kb1 = [0, kseg];
kl  = [kseg + kgap, 2*kseg + kgap];
kb2 = [2*kseg + 2*kgap, D];

// cell bay: + plate on the bottom wall, spring under the top block
zbw1 = sz0 + 1.5;                                      // bottom wall of the cell bay
cell_bot = zbw1 - seat + con_t + btn_h;                // the cell stands on the + button
pk_z0 = v5 ? z_shelf + p5_top_w - p5_foil_l - p5_tape_l : zbw1 + pouch_clr;  pk_z1 = v5 ? z_shelf + p5_top_w : pk_z0 + pouch_l;   // v5: the taped end is the bottom of the pouch        // pouch: its bottom and top
ztw0 = pouch ? pk_z1 + pouch_clr + pouch_gap : cell_bot + cell_lmax + cell_wrap + spr_min + 1.0 + con_t - seat;   // underside of the top block
ztw1 = z_shelf;
lock_z = v5 ? fz1 - 12 : (ztw0 + z_shelf)/2;  lock_x = v5 ? sx0 + 4.5 : sx0 + 5;
roof_t = 1.2;

cell_top = cell_bot + cell_l + cell_wrap;
spr_work = ztw0 + seat - con_t - cell_top;
spr_work_max = ztw0 + seat - con_t - (cell_bot + cell_lmax + cell_wrap);
win_y0 = cy - cr - 0.15;  win_y1 = cy + cr + 0.15;     // cell window in the left wall
win_z0 = cell_bot + tuck;  win_z1 = cell_bot + cell_lmax + cell_wrap + 2.0;

// Feather pads (case coordinates), from Adafruit's board file: distance from the USB end
xr = fx1 - 1.27;  xl = fx0 + 1.27;    // 16-pin row (right) and 12-pin row (left, next to the cell)
z_A1 = fz0 + 19.05;  z_A0 = fz0 + 16.51;  z_GND = fz0 + 13.97;
z_27 = fz0 + 29.21;  z_BAT = fz0 + 16.51; z_EN = fz0 + 19.05;
hole_u = stock ? hole_x_stock : pouch ? hole_u_p : hole_x;
hx = ix0 + hole_u;  hy = iy0 + (pouch ? top_d/2 : ins_d/2);         // wire hole in the can (pouch: where the wires leave the frame)
pegs = [[fx0 + f_hole, fz0 + f_hole], [fx1 - f_hole, fz0 + f_hole], [fx1 - f_hole, fz1 - f_hole]];

echo(str("CASE W=", W, " D=", D, " H=", H, "  body=", Hb, "  lid=", Lh));
if (!pouch) echo(str("CELL spring working height: ", spr_work, " (this cell), ", spr_work_max, " (longest cell); free ", spr_free, ", solid ", spr_min));
pcx5 = ix0 + p5_u;   // v5: the pouch's centre line, in the middle of the insert's battery space
pk_x0 = v5 ? pcx5 - p5_w/2 : wall + pouch_clr;  pk_y1 = spy - (v5 ? p5_clr : pouch_clr);  pk_y0 = pk_y1 - (v5 ? p5_t : pouch_t);     // pouch: its left face, and its front and back faces
pb_z0 = pk_z1 - (pouch_l - pouch_foil_l);                                           // pouch: where the protection board starts
if (v5) {
  pk_zf = pk_z0 + p5_tape_l;   // the foil body starts here
  echo(str("POUCH v5: pouch z ", pk_z0 - fz1, "..", pk_z1 - fz1, " above the Feather top; foil lower edge ", pk_zf - fz1, " above the Feather top edge (want ", p5_foil_gap, "); taped end overlaps the module over ", fz1 - pk_z0, " mm"));
  echo(str("POUCH v5 depth stack: front wall ", wall, ", air ", pk_y0 - wall, ", foil ", p5_t, ", air ", spy - pk_y1, ", plate ", sl_t, ", wall ", D - spy - sl_t, "; over the module: taped end ", p5_tape_t, " + air to the module ", (fy_front - 2.4) - (pk_y0 + p5_tape_t), " (module surface y ", fy_front - 2.4, ")"));
  echo(str("POUCH v5 antenna: foil to the Feather top (antenna) edge ", pk_zf - fz1, " mm; taped end lies over the antenna end with ", (fy_front - 2.4) - (pk_y0 + p5_tape_t), " mm air in depth"));
  if (pk_zf - fz1 < p5_foil_gap || (fy_front - 2.4) - (pk_y0 + p5_tape_t) < p5_clr || pk_z1 > z_shelf + 15.6 - p5_clr) echo("POUCH WARNING v5: the pouch does not fit its rules");
}
if (pouch && !v5) {
  echo(str("POUCH pocket x ", pk_x0 - pouch_clr, "..", dv0, "  y ", sy0, "..", spy, " (", spy - sy0, " deep)  z ", zbw1, "..", ztw0));
  echo(str("POUCH foil top to antenna end: ", fz1 - pb_z0, " mm (need ", ant_clear, ");  protection board top to antenna end: ", fz1 - pk_z1));
  echo(str("SCREW wall ", scr_wall, ", seat under the counterbore ", scr_wall - scr_cb, ", air gap to the frame ", scr_gap, ", reach into the frame ", scr_len - (scr_wall - scr_cb) - scr_gap, " mm (want 2.5 or more); hole at u=", scr_u, " (", scr_u - fu0, " from the frame's left tip, ", fu1 - scr_u, " from its right tip)"));
  echo(str("TOPBOX clearance in depth ", top_fit_y, " per side; wall at the chrome pocket ", wall - top_ey, "; wall elsewhere ", wall));
  echo(str("FRAME centre y ", iy0 + fv_c, " (case centre ", D/2, "); chrome box centre y ", iy0 + top_d/2, "; frame to back wall ", D - wall - (iy0 + fv_c + frame_t/2), ", to front wall ", iy0 + fv_c - frame_t/2 - wall));
  if (fz1 - pb_z0 < ant_clear || spy - sy0 < pouch_t + 2*pouch_clr) echo("POUCH WARNING: the pouch does not fit its rules");
}

// ---------- helpers ----------
module rr2(w, d, r) { translate([r, r]) offset(r) square([w - 2*r, d - 2*r]); }
function corners(w, d, r) = [[r, r], [w - r, r], [r, d - r], [w - r, d - r]];
module stadium(l, w, h) { hull() for (s = [-1, 1]) translate([s*(l - w)/2, 0, 0]) cylinder(d = w, h = h); }
module yslab(y0, y1) { translate([-50, y0, -50]) cube([W + 100, y1 - y0, H + 100]); }
module ycyl(r, y0, y1) { translate([px, y0, pz]) rotate([-90, 0, 0]) cylinder(r = r, h = y1 - y0); }
// a block on a front/back wall, with a 45 degree taper underneath so it prints without support
module wall_block(x0, x1, y0, y1, z0, z1, wall_y) {
  hull() {
    translate([x0, y0, z0]) cube([x1 - x0, y1 - y0, z1 - z0]);
    translate([x0, wall_y - 0.005, z0 - (y1 - y0)]) cube([x1 - x0, 0.01, 0.01]);
  }
}

// ---------- outer shapes ----------
module body_outer() {
  hull() {
    for (c = corners(W, D, rv)) translate([c[0], c[1], rb])
      rotate_extrude($fn = 48) translate([rv - rb, 0]) circle(rb, $fn = 24);
    translate([0, 0, rb]) linear_extrude(Hb - rb - (v7 ? 0 : seam)) rr2(W, D, rv);
    if (!v7) translate([seam, seam, Hb - 0.01]) linear_extrude(0.01) rr2(W - 2*seam, D - 2*seam, rv - seam);
  }
}
module lid_outer() {
  hull() {
    translate([seam, seam, Hb]) linear_extrude(0.01) rr2(W - 2*seam, D - 2*seam, rv - seam);
    translate([0, 0, Hb + seam]) linear_extrude(Lh - seam - rt) rr2(W, D, rv);
    for (c = corners(W, D, rv)) translate([c[0], c[1], H - rt])
      rotate_extrude($fn = 48) translate([rv - rt, 0]) circle(rt, $fn = 24);
  }
}

// ---------- hinge ----------
module body_knuckle(y0, y1) {
  hull() { ycyl(rk, y0, y1); translate([0, y0, pz - 8]) cube([0.01, y1 - y0, 8]); }
  translate([px, y0, pz - 3.5]) cube([wall - px, y1 - y0, 3.5]);
}
module lid_knuckle(y0, y1) {
  hull() { ycyl(rk, y0, y1); translate([0, y0, pz]) cube([0.01, y1 - y0, 8]); }
  translate([px, y0, pz]) cube([wall - px, y1 - y0, 3.5]);
}
// ---------- lid latch (pouch): a thin spring fin on the body's far wall, a slot and a bump in the lid's far wall ----------
// The fin stands on the wall top, flush with the wall's inner face, so it never narrows the opening the sled drops through. The lid wall has a slot that takes the fin. The fin's ridge faces the wall; the bump sits on the slot's outer face.
// Shut, the bump sits 0.1 mm under the ridge. Lifting the lid presses the bump on the ridge and bends the fin (the spring) by latch_h + ridge_h - latch_c (0.3 mm), plus a little more from the lid's swing.
// Force estimate: fin = cantilever, stiffness k = E b t^3 / (4 L^3), b = latch_l + 1, t = latch_t, L = latch_z. Opening force of both latches = 2 k d (tan(ramp) + mu) / (1 - mu tan(ramp)), ramp 45 deg, mu 0.4.
latch_ys = [wall + 3.5, D - wall - 3.5];       // centres along the depth
latch_xi = wall + W_in;                         // the far wall's inner face
module trap_x(l, h, w, tip) {   // a bar along y (length l), trapezoid section in x-z: base w tall on x = 0, tip tall at x = h
  rotate([90, 0, 0]) translate([0, 0, -l/2]) linear_extrude(l) polygon([[0, -w/2], [h, -tip/2], [h, tip/2], [0, w/2]]);
}
function latch_force(E) = let(k = E*(latch_l + 1)*pow(latch_t, 3)/(4*pow(latch_z, 3)), d = latch_h + ridge_h - latch_c + 0.05) 2*k*d*(1 + 0.4)/(1 - 0.4);   // both latches, ramp 45 deg, mu 0.4, E in N/mm2
echo(str("LATCH open force (both latches): PETG ", latch_force(1200), " N, PLA ", latch_force(2000), " N; click depth ", latch_h + ridge_h - latch_c, " mm; lid skin ", wall - latch_t - latch_c, " mm"));
module latch_fins() if (pouch && latch_on) for (y = latch_ys) {
  translate([latch_xi, y - (latch_l + 1)/2, Hb - 0.01]) cube([latch_t, latch_l + 1, latch_fh + 0.01]);
  translate([latch_xi + latch_t, y, Hb + latch_z]) trap_x(latch_l + 1, ridge_h, latch_w, 0.3);
}
module lid_slots() if (pouch && latch_on) for (y = latch_ys)
  translate([latch_xi - 0.01, y - (latch_l + 1)/2 - 0.3, Hb - 1]) cube([latch_t + latch_c + 0.01, latch_l + 1.6, latch_fh + 1.5 + 1]);
module lid_bumps() if (pouch && latch_on) for (y = latch_ys)
  translate([latch_xi + latch_t + latch_c, y, Hb + latch_z - latch_w - 0.1]) mirror([1, 0, 0]) trap_x(latch_l, latch_h, latch_w, 0.3);
module pin_hole() { ycyl(pin_d/2, -1, D + 1); }
module thumb_scoop() { translate([W + 8 - 1.2, D/2, Hb]) sphere(8, $fn = 64); }

// ---------- body: a plain tube with a floor ----------
module cell_window() {     // top corners sloped so the opening prints without support
  hull() {
    translate([-1, win_y0, win_z0]) cube([wall + 1.7, win_y1 - win_y0, win_z1 - win_z0 - 1.6]);
    translate([-1, win_y0 + 1.6, win_z1 - 0.01]) cube([wall + 1.7, win_y1 - win_y0 - 3.2, 0.01]);
  }
}
module body() {
  difference() {
    union() {
      body_outer();
      if (body_lid && !v6) { body_knuckle(kb1[0], kb1[1]); body_knuckle(kb2[0], kb2[1]); }
    }
    translate([wall, wall, floor_t]) linear_extrude(Hb) rr2(W_in, D_in, 0.6);     // one tall cavity
    if (v7) translate([wall - v5_pocket, wall - top_ey, Hb - p7_lip_d - 0.4]) linear_extrude(p7_lip_d + 1.4) rr2(W_in + 2*v5_pocket, D_in + 2*top_ey, 0.6);   // v7: the mouth the collar's lip goes into: walls 1.2
    else if (pouch) translate([wall - (v5 ? v5_pocket : 0), wall - top_ey, z_shelf + ins_top_z]) linear_extrude(Hb - z_shelf - ins_top_z + 1) rr2(W_in + (v6 ? 2 : v5 ? 1 : 0)*(v5 ? v5_pocket : 0), D_in + 2*top_ey, 0.6);   // the chrome box's pocket: wider in depth, walls thinned locally
    if (pouch) translate([fxc, usb_y, 0]) {
      translate([0, 0, -1]) usb_slot(floor_t + 2, 0, 0);
      translate([0, 0, floor_t - usb_cin]) usb_slot(usb_cin + 0.01, 0, usb_cin);      // inside lead-in
      translate([0, 0, -0.01]) usb_slot(usb_cout + 0.01, usb_cout, 0);                // outside slope
    }
    else translate([fxc, usb_y, -1]) rotate([0, 0, 0]) hull() for (s = [-1, 1]) translate([s*(usb_port[0] - usb_port[1])/2, 0, 0]) cylinder(d = usb_port[1], h = floor_t + 2);
    if (c10) cell_window();
    if (c10) translate([cx, cy, floor_t]) cylinder(r = cr + 0.15, h = win_z0 - floor_t + 0.01);   // relief behind the lip that holds the cell's bottom end
    if (!v7) translate([lock_x, D - wall - 1, lock_z]) rotate([-90, 0, 0]) cylinder(d = lock_d, h = wall + 2, $fn = 24);   // lock pin
    if (v7) { if (p7_screw) screw7_holes(); } else if (pouch) frame_screw_holes();
    if (v7) grooves7();
    if (v6 && p5_rails) rail_reliefs();   // v6: grooves in both side walls, open at the top, for the rails
    if (body_lid && !v6) {
      intersection() { ycyl(rk + hclear, -1, D + 1); yslab(kl[0] - kgap, kl[1] + kgap); }
      pin_hole();
      thumb_scoop();
    }
  }
  if (body_lid && !v6) latch_fins();
}

// ---------- sled: carries the Feather, the cell, the contacts and the wires ----------
module sled() {
  rl = v6 ? p6_relief : 0;
  cx0 = (v5 && p5_rails) ? wall - rl + p5_rail_cb : sx0;  cx1 = (v5 && p5_rails) ? W - wall + rl - p5_rail_cb : sx1;   // v5 rails: 0.2 from the body wall (the rest of the sled keeps 0.3)
  intersection() { sled_raw(); translate([cx0, sy0, 0]) linear_extrude(Hb) rr2(cx1 - cx0, sy1 - sy0, 0.5); }
}
module sled_raw() { if (v5) sled_raw5(); else sled_raw4(); }
module sled_raw4() {
  difference() {
    union() {
      translate([sx0, spy, sz0]) cube([sx1 - sx0, sl_t, z_shelf - sz0]);                    // back plate
      translate([dv0, sy0, sz0]) cube([sl_wall, sy1 - sy0, z_shelf - sz0]);                 // divider
      if (!stock) translate([sx0, sy0, sz0]) cube([bay_w + 0.01, sy1 - sy0, zbw1 - sz0]);   // cell bay, bottom wall
      translate([sx0, sy0, ztw0]) cube([bay_w + 0.01, sy1 - sy0, ztw1 - ztw0]);             // cell bay, top block
      translate([dv1 - 0.01, fy_back + 0.5, sz0]) cube([sx1 - dv1, sy1 - fy_back - 0.5, max(0.01, fz0 - 0.1 - sz0)]);  // rail under the board (pouch: none, the board end is level with the floor)
      translate([dv1 - 0.01, sy0, z_shelf - roof_t]) cube([sx1 - dv1, sy1 - sy0, roof_t]); // roof: the insert stands here
      for (p = pegs) translate([p[0], fy_back, p[1]]) rotate([-90, 0, 0]) cylinder(d = 4.6, h = spy - fy_back + 0.01);
      translate([dv1 - 0.01, fy_back + 0.15, fz1 - 5]) cube([0.7, spy - fy_back, 4.5]);     // rest for the fourth corner
      if (pouch) frame_horns();
    }
    if (c10) {
    // contact seats, open to the front so the contacts slide in
    translate([pcx - con_w/2 - 0.15, sy0 - 1, zbw1 - seat]) cube([con_w + 0.3, cy + con_w/2 + 0.15 - sy0 + 1, seat + 0.01]);
    translate([pcx - con_w/2 - 0.15, sy0 - 1, ztw0 - 0.01]) cube([con_w + 0.3, cy + con_w/2 + 0.15 - sy0 + 1, seat + 0.01]);
    translate([pcx, spy - 3.6, zbw1 - seat]) cube([dv0 - pcx + 0.01, 3.6, seat + 0.01]);         // room for the plate's solder tab
    translate([pcx, sy0 - 1, ztw0 - 0.01]) cube([dv0 - pcx + 0.01, 4.6, seat + 0.01]);          // and the spring's
    }
    if (!stock) {
    // one slot through the divider for the two cell leads, open to the front
    translate([dv0 - 0.1, sy0 - 1, z_GND - 2.2]) cube([sl_wall + 0.2, spy - sy0 + 1, z_BAT - z_GND + 4.4]);
    }
    // lock pin
    translate([lock_x, sy1 - 7, lock_z]) rotate([-90, 0, 0]) cylinder(d = lock_d + 0.1, h = 8, $fn = 24);
    // polarity marks in the back plate, behind the cell's ends
    if (c10) translate([cx, spy - 0.01, zbw1 + 5]) { translate([-2.5, 0, -0.5]) cube([5, 0.45, 1]); translate([-0.5, 0, -2.5]) cube([1, 0.45, 5]); }
    if (c10) translate([cx - 2.5, spy - 0.01, ztw0 - 5.5]) cube([5, 0.45, 1]);
    // roof notch under the can's wire hole
    if (pouch) translate([hx - wex_w/2 - 0.5, sy0 - 1, z_shelf - stub_relief]) cube([ix0 + fu1 + 0.1 - (hx - wex_w/2 - 0.5), hy + 4.0 - sy0 + 1, stub_relief + 0.5]);   // wires and pin stub: from the hole to the end of the frame, through the roof
    else translate([hx - hd/2 - 0.6, sy0 - 1, z_shelf - roof_t - 1]) cube([hd + 1.2, hy + hd/2 + 1.2 - sy0 + 1, roof_t + 2]);
  }
  for (p = pegs) translate([p[0], fy_front - 0.6, p[1]]) rotate([-90, 0, 0]) cylinder(d = peg_d, h = f_pcb + 0.6 + 0.01, $fn = 24);
}

// v5 sled: back plate, a roof in two strips either side of the pouch, three locators for the frame, a lock block, two pins
rx0 = pcx5 - p5_w/2 - p5_clr;  rx1 = pcx5 + p5_w/2 + p5_clr;           // the roof's opening for the pouch
nx0 = hx - 1.7;  nx1 = ix0 + 34.0;  ny1 = hy + 4.2;              // the roof notch for the wires and the micro-USB socket
xl_s = fx0 + 1.27;  xr_s = fx1 - 1.27;                                // pin rows (the joints sit behind them)
module sled_raw5() {
  difference() {
    union() {
      translate([sx0, spy, sz0]) cube([sx1 - sx0, sl_t, z_shelf - sz0]);                                   // back plate
      difference() {
        translate([sx0, sy0, z_shelf - roof_t]) cube([sx1 - sx0, sy1 - sy0, roof_t]);                      // roof
        translate([rx0, sy0 - 1, z_shelf - roof_t - 1]) cube([rx1 - rx0, spy - sy0 + 1, roof_t + 2]);       // the pouch passes here
        translate([min(rx0, nx0), sy0 - 1, z_shelf - roof_t - 1]) cube([nx1 - min(rx0, nx0), ny1 - sy0 + 1, roof_t + 2]);   // one opening from the pouch to the wires and the micro-USB socket: the pouch can sit anywhere in it
      }
      // the frame's rails (or, with p5_rails off: back lips on the plate and one front rib on the left strip)
      if (p5_rails) rails5();
      else {
        for (x0 = [sx0 + 1.0, sx1 - 4.0]) translate([x0, spy, z_shelf - 0.01]) cube([2.2, sl_t, 6]);
        translate([sx0 + 0.5, sy0, z_shelf - 0.01]) cube([1.9, iy0 + fv_c - frame_t/2 - ins_fit - sy0, 6]);
      }
      // lock block: the 1.75 mm pin enters it from the back wall
      if (!v7) translate([lock_x - 2.2, sy1 - 8.0, lock_z - 2.2]) cube([4.4, 8.0 - 0.0, 4.4]);
      // two pins through the board's bottom mounting holes, and one at the top right
      for (p = concat(pegs, [[fx0 + f_hole, fz1 - f_hole]])) translate([p[0], fy_front - 0.6, p[1]]) rotate([-90, 0, 0]) cylinder(d = peg_d, h = f_pcb + 0.6 + 0.01, $fn = 24);   // four pins; melt their 0.6 mm tips flat with a soldering iron to hold the board down
    }
    // lock pin hole
    if (!v7) translate([lock_x, sy1 - 7.5, lock_z]) rotate([-90, 0, 0]) cylinder(d = lock_d + 0.1, h = 8, $fn = 24);
    if (v7) screw7_rail_hole();   // the screw passes the left rail
    // joint slots behind the pad rows, through the plate: right row (A1, A0, GND), left row (27, and BAT with the red lead)
    translate([xr_s - 1.4, spy - 0.3, z_GND - 1.4]) cube([sx1 + 1 - xr_s + 1.4, sl_t + 1, z_A1 - z_GND + 2.8]);
    translate([10.0, spy - 0.3, z_BAT - 3.0]) cube([xl_s + 1.4 - 10.0, sl_t + 1, 5.0]);
    translate([xl_s - 1.4, spy - 0.3, z_27 - 1.4]) cube([2.8, sl_t + 1, 2.8]);
  }
}

// pouch: the bare frame's outline, centred on (0, 0): flat faces, and a circular arc at each narrow end (chord frame_t, sagitta fr_sag)
function fr_arc(sx) = let(a = asin((frame_t/2)/fr_R)) [for (i = [0:24]) let(t = -a + 2*a*i/24) [sx*(fw_mid/2 - fr_R + fr_R*cos(t)), fr_R*sin(t)]];
module frame_2d(r = 0) { offset(r = r) polygon(concat(fr_arc(1), [for (i = [24:-1:0]) fr_arc(-1)[i]])); }
module frame_at() translate([ix0 + fu0 + fw_mid/2, iy0 + fv_c]) children();
// pouch: two curved walls on the sled roof that hug the frame's ends, ins_fit away. Each runs back to the sled's back plate, so it prints standing on the bed.
module frame_horns(z0 = z_shelf - 0.01, z1 = z_shelf + frame_h - ins_zfit, y1 = sy1) {
  frame_at() translate([0, 0, z0]) linear_extrude(z1 - z0) difference() {
    union() for (sx = [-1, 1]) translate([sx > 0 ? fw_mid/2 - 6 : -(fw_mid/2 + ins_fit + pk_wall), -(frame_t/2 + ins_fit)])
      square([6 + ins_fit + pk_wall, y1 - (iy0 + fv_c) + frame_t/2 + ins_fit]);
    frame_2d(ins_fit);
  }
}
// v5 rails: walls that follow the frame's curved ends, from the roof strips up to the frame's top and back to the sled's back face.
// Corner space: body wall to frame = 1.54 (left) and 2.14 (right) at the frame's faces, but only 0.5 (left) and 1.1 (right) at mid-thickness.
// So the right rail wraps the whole end. The left rail keeps only the parts at least p5_rail_web thick: a back piece (full height, on the plate)
// and a front hook (short, hanging from the roof strip). A part thinner than p5_rail_web is left out.
module rails5() {
  cx = ix0 + fu0 + fw_mid/2;  cy = iy0 + fv_c;
  rl = v6 ? p6_relief : 0;
  xb0 = wall - rl + p5_rail_cb;  xb1 = W - wall + rl - p5_rail_cb;
  yf = cy - frame_t/2 - p5_rail_cf;                                  // the rails end at the frame's front face plane, as in v4
  ztop = v7 ? Hb - p7_lip_d - 0.4 - 0.4 : z_shelf + frame_h - ins_zfit;     // v7: the rails end below the collar's lip
  module end2d(sd) {                                                 // the zone of one end: from the body wall to p5_rail_in inside the frame's tip, but only over the roof strip
    xt = cx + sd*fw_mid/2;
    xa = sd < 0 ? xb0 : max(xt - p5_rail_in, nx1);
    xz = sd < 0 ? min(xt + p5_rail_in, rx0) : xb1;
    translate([xa, yf]) square([xz - xa, sy1 - yf]);
  }
  module rail2d(sd) {
    r = p5_rail_web/2;
    offset(r = r) offset(delta = -r) difference() {              // opening: parts thinner than p5_rail_web go
      end2d(sd);
      translate([cx, cy]) frame_2d(p5_rail_cf);
    }
  }
  // right rail: the whole end, full height
  translate([0, 0, z_shelf - roof_t]) linear_extrude(ztop - (z_shelf - roof_t)) rail2d(1);
  if (v6) translate([0, 0, z_shelf - roof_t]) linear_extrude(ztop - (z_shelf - roof_t)) rail2d(-1);     // v6: the left rail is a full wrap too
  else {   // left rail: back piece full height, front hook short
    translate([0, 0, z_shelf - roof_t]) linear_extrude(ztop - (z_shelf - roof_t)) intersection() { rail2d(-1); translate([0, cy]) square([W, D]); }
    translate([0, 0, z_shelf - roof_t]) linear_extrude(roof_t + p5_hook_h) intersection() { rail2d(-1); translate([0, 0]) square([W, cy]); }
  }
}
// v6: a groove in each side wall behind a rail, from the rail's foot to the body's top (the rails slide down it)
module rail_reliefs() {
  yf = iy0 + fv_c - frame_t/2 - p5_rail_cf - 0.3;
  for (sd = [0, 1]) translate([sd ? W - wall - 0.01 : wall - p6_relief, yf, z_shelf - roof_t - 0.3 - p7_groove_dn]) cube([p6_relief + 0.01, D - wall - yf, Hb - (z_shelf - roof_t - 0.3 - p7_groove_dn) + 1]);
  for (sd = [0, 1]) translate([sd ? W - wall - 0.7 : wall - 0.01, D - wall - 0.7, z_shelf - roof_t - 0.3 - p7_groove_dn]) cube([0.71, 0.71, Hb - (z_shelf - roof_t - 0.3 - p7_groove_dn) + 1]);   // and the rounded back corners, where the rail's end reaches
}
// ---------- v7: the screw in the frame's lever-side end, the collar, the grooves ----------
screw7_z = z_shelf + frame_h - p7_scr_drop;                      // the screw's height (case coordinates)
module sx(x) translate([x, iy0 + fv_c, screw7_z]) rotate([90, 0, 90]) children();   // axis +x; the 2D plane runs y (width) and z (height)
module screw7_holes() {                                          // the case hole: an oval, a counterbore for the head, all from the left face
  sx(-1) linear_extrude(wall + 1.5) slot2d(p7_hole_w, p7_hole_h);
  if (scr_cb > 0) sx(-1) linear_extrude(scr_cb + 1) slot2d(scr_head_d + (p7_hole_w - p7_hole_h), scr_head_d);
}
module screw7_rail_hole() sx(0.5) linear_extrude(wall + 2.5) slot2d(p7_hole_w + 0.4, p7_hole_h + 0.4);
module screw7_m() sx(scr_cb) cylinder(d = 2.0, h = scr_len, $fn = 20);                  // from under the head to the tip
function plate_half(dy) = top_w/2 - (p7_plate_r - sqrt(p7_plate_r*p7_plate_r - dy*dy));
p7_plate_r = ((p7_plate_d/2)*(p7_plate_d/2) + p7_plate_sag*p7_plate_sag)/(2*p7_plate_sag);
module plate_2d(inset = 0, inset_x = -1) {                           // the chrome plate's outline, centred on (0, 0). inset: at the front and back, inset_x: at the ends (default: the same)
  ix = inset_x < 0 ? inset : inset_x;
  hd = p7_plate_d/2 - inset;
  polygon(concat([for (i = [0:30]) let(dy = -hd + 2*hd*i/30) [plate_half(dy) - ix, dy]], [for (i = [30:-1:0]) let(dy = -hd + 2*hd*i/30) [-(plate_half(dy) - ix), dy]]));
}
module mouth_2d() translate([wall - v5_pocket, wall - top_ey]) rr2(W_in + 2*v5_pocket, D_in + 2*top_ey, 0.6);
module collar_bumps(grow = 0) {                                  // the bumps on the lip's long sides (grow > 0: the grooves in the case wall)
  y0 = wall - top_ey;                                            // the mouth wall's face, front
  zb = Hb - p7_bump_z;
  for (sd = [0, 1], xc = [11, 29]) translate([xc - p7_bump_l/2 - grow, 0, 0]) rotate([90, 0, 90]) linear_extrude(p7_bump_l + 2*grow) {
    if (grow == 0) {
      yl = sd ? D - y0 - p7_lip_air : y0 + p7_lip_air; sg = sd ? 1 : -1;
      polygon([[yl - sg*0.05, zb - 0.8], [yl + sg*p7_bump_h, zb - 0.3], [yl + sg*p7_bump_h, zb + 0.3], [yl - sg*0.05, zb + 0.8]]);
    } else {
      yw = sd ? D - y0 : y0; sg = sd ? 1 : -1; gd = p7_bump_h + 0.05;   // groove depth into the wall: 0.35
      polygon([[yw - sg*0.01, zb - 0.9], [yw + sg*gd, zb - 0.5], [yw + sg*gd, zb + 0.5], [yw - sg*0.01, zb + 0.9]]);
    }
  }
}
module grooves7() collar_bumps(0.2);
module collar_opening() {   // the white frame's outline + p7_open, with a lobe at the front for the pouch and the wires, and one at the back right for the Feather's board edge
  frame_at() frame_2d(p7_open);
  translate([pk_x0 - 0.2, pk_y0 - 0.2]) square([p7_lobe_x1 - (pk_x0 - 0.2), iy0 + fv_c - (pk_y0 - 0.2)]);
  if (p7_feather_lobe) translate([p7_lobe_x0, fy_front - 0.15]) square([fx0 + f_w + 0.15 - p7_lobe_x0, spy + 0.15 - (fy_front - 0.15)]);
}
module collar() {
  z0 = Hb;  zt = z_shelf + frame_h - p7_top_gap;
  difference() {
    union() {
      hull() {
        translate([0, 0, z0]) linear_extrude(0.01) rr2(W, D, rv);
        translate([ix0 + top_w/2, iy0 + fv_c, zt - 0.01]) linear_extrude(0.01) plate_2d(p7_top_in, p7_top_in_x);
      }
      translate([0, 0, z0 - p7_lip_d]) linear_extrude(p7_lip_d + 0.01) offset(delta = -p7_lip_air) mouth_2d();
      collar_bumps(0);
    }
    translate([0, 0, z0 - p7_lip_d - 1]) linear_extrude(zt - z0 + p7_lip_d + 2) collar_opening();
  }
}
module mouth_test() intersection() { body(); translate([-10, -10, Hb - 20]) cube([60, 40, 30]); }
module screw_y(y) translate([ix0 + scr_u, y, z_shelf + fpin_z]) rotate([-90, 0, 0]) children();
module slot2d(w, h) hull() for (sx = [-1, 1]) translate([sx*(w - h)/2, 0]) circle(d = h, $fn = 24);   // w wide, h tall, centred
// the screw hole in the wall: thinned to scr_wall, a clearance hole, and a shallow counterbore for the head
module frame_screw_holes() {
  th = wall - scr_wall;                                 // how much the wall is thinned
  // screw_y turns the cylinder axis to +y, so the slot's width runs along x and its height along z (the rotation maps y to -z)
  if (scr_side == "front") {
    screw_y(-1) linear_extrude(iy0 + fv_c - frame_t/2 + 1.2) slot2d(scr_slot_w, scr_hole_d);   // through: from outside to the frame face
    screw_y(-1) cylinder(d = scr_head_d + 3, h = th + 1, $fn = 32);
    if (scr_cb > 0) screw_y(th) linear_extrude(scr_cb) slot2d(scr_head_d + (scr_slot_w - scr_hole_d), scr_head_d);
  } else {
    screw_y(iy0 + fv_c + frame_t/2 - 0.2) linear_extrude(D + 1 - (iy0 + fv_c + frame_t/2 - 0.2)) slot2d(scr_slot_w, scr_hole_d);   // through: from outside to the frame face, past all the wall and any sled material
    screw_y(D - th) cylinder(d = scr_head_d + 3, h = th + 1, $fn = 32);
    if (scr_cb > 0) screw_y(D - th - scr_cb) linear_extrude(scr_cb + 0.01) slot2d(scr_head_d + (scr_slot_w - scr_hole_d), scr_head_d);
  }
}
module frame_screw_m() { if (v7) screw7_m(); else frame_screw_old_m(); }
module frame_screw_old_m() {   // the screw, from under its head to its tip, for pictures and checks
  ys = scr_side == "front" ? wall - scr_wall + scr_cb : D - (wall - scr_wall) - scr_cb;   // underside of the head
  if (scr_side == "front") screw_y(ys) cylinder(d = 2.0, h = scr_len, $fn = 20);
  else screw_y(ys - scr_len) cylinder(d = 2.0, h = scr_len, $fn = 20);
}

// ---------- lid ----------
module lid() {
  difference() {
    union() { lid_outer(); lid_knuckle(kl[0], kl[1]); }
    translate([wall, wall - top_ey, Hb - 1]) linear_extrude(H - top_t - Hb + 1) rr2(W_in, D_in + 2*top_ey, 0.6);
    intersection() { ycyl(rk + hclear, -1, D + 1); union() { yslab(-1, kl[0]); yslab(kl[1], D + 1); } }
    pin_hole();
    thumb_scoop();
    lid_slots();
    if (v5) translate([wall - v5_pocket, wall - top_ey, Hb - 1]) cube([v5_pocket + 0.01, D_in + 2*top_ey, 1.7]);   // the hinge-side wall is thin where the flange's top edge reaches into the lid
  }
  lid_bumps();
}

// ---------- fit test: floor with the USB port and the foot of the cell window, and the ring the insert slides in ----------
module fit_test() {
  intersection() { body(); translate([-10, -10, -1]) cube([W + 20, D + 20, 9]); }
  translate([W + 8, 0, -(Hb - (pouch ? 9 : 6))]) {
    if (!pouch) intersection() { body(); translate([-10, -10, Hb - 6]) cube([W + 20, D + 20, 6]); }
    if (v5) difference() { translate([0, 0, Hb - 9]) linear_extrude(9) difference() { rr2(W, D, rv); translate([wall, wall]) rr2(W_in, D_in, 0.6); }; frame_screw_holes(); }
    // pouch: a ring with the same curved pocket as the sled's walls (frame outline + ins_fit), and the screw hole at its real height above the frame's bottom
    if (pouch && !v5) difference() {
      frame_at() translate([0, 0, Hb - 9]) linear_extrude(9) difference() { frame_2d(ins_fit + wall); frame_2d(ins_fit); }
      frame_screw_holes();
    }
  }
}

// ---------- stand-in parts, for pictures and checks only ----------
module frame_env_m() frame_at() translate([0, 0, z_shelf]) linear_extrude(frame_h) frame_2d(0);
module insert_dummy() {
  if (pouch) difference() {    // the frame, the flange, the chimney block and the lever
    union() { frame_env_m(); ins_top_env_m(); }
    if (v5) pouch_pocket_dummy();   // v5: the pouch lies in the frame
  } else difference() {
    union() {
      translate([ix0, iy0, z_shelf]) linear_extrude(ins_h) rr2(ins_w, ins_d, 1.2);
      translate([ix0, iy0, Hb]) linear_extrude(3.2) rr2(ins_w, ins_d, 1.2);
      difference() {
        translate([ix0 + 7.6, iy0 + 0.6, Hb + 3]) cube([16.8, ins_d - 1.2, top_h - 3]);
        for (i = [0:2]) for (j = [0:1]) translate([ix0 + 10.6 + i*5.4, -1, Hb + 7.5 + j*5.6]) rotate([-90, 0, 0]) cylinder(d = 2.4, h = D + 2);
      }
      translate([ix0 + 1.0, iy0 + 3, Hb + 3]) cube([5.4, ins_d - 6, 15]);
      translate([ix0 + 25.4, iy0 + 1.2, Hb + 3]) hull() { cube([9, ins_d - 2.4, 6]); translate([2, 0, 0]) cube([5, ins_d - 2.4, 11.5]); }
    }
    translate([hx, hy, z_shelf - 1]) cylinder(d = hd, h = 4, $fn = 24);
    translate([ix0 + 0.5, iy0 + 0.5, z_shelf + 0.5]) cube([ins_w - 1, ins_d - 1, 6]);
  }
}
module f_pcb_m() { difference() {
  translate([fx0, fy_front, fz0]) cube([f_w, f_pcb, f_l]);
  for (x = [fx0 + f_hole, fx1 - f_hole]) for (z = [fz0 + f_hole, fz1 - f_hole]) translate([x, fy_front - 1, z]) rotate([-90, 0, 0]) cylinder(d = 2.54, h = 4, $fn = 20);
} }
module f_mod_m() { translate([fxc - 6.6, fy_front - 2.4, fz0 + 33.77]) cube([13.2, 2.4, 16.6]); }
// USB-C opening: stadium around the receptacle shell, grown by g0 at the bottom and g1 at the top
module usb_slot(h, g0, g1) { hull() for (sx = [-1, 1]) translate([sx*((usb_w - usb_h)/2), 0, 0]) cylinder(h = h, d1 = usb_h + 2*usb_fit + 2*g0, d2 = usb_h + 2*usb_fit + 2*g1, $fn = 40); }
module f_usb_m() { w = pouch ? usb_w : 8.94;  h = pouch ? usb_h : 3.2;  translate([fxc - w/2, usb_y - (pouch ? h/2 : 1.63), fz0 - f_usb]) cube([w, h, 7.35]); }
module f_jst_m() { translate([fx1 - 22.5, fy_front - f_comp, fz0 + 6.79]) cube([9.2, f_comp, 8.4]); }
module f_parts_m() {       // buttons, STEMMA QT socket, chips: heights are rough
  for (z = [9.25, 23.73]) translate([fx1 - 7.88, fy_front - 1.9, fz0 + z]) cube([3.06, 1.9, 5.0]);
  translate([fx1 - 19.15, fy_front - 3.0, fz0 + 28.02]) cube([6.8, 3.0, 4.22]);
  translate([fx1 - 11.16, fy_front - 0.9, fz0 + 18.11]) cube([4.8, 0.9, 4.8]);
  translate([fx1 - 8.0, fy_front - 1.0, fz0 + 28.99]) cube([3.8, 1.0, 4.5]);
}
module f_pads_m() {
  for (i = [0:15]) translate([xr, fy_front - 0.06, fz0 + 6.35 + 2.54*i]) rotate([-90, 0, 0]) cylinder(d = 1.8, h = f_pcb + 0.12, $fn = 16);
  for (i = [0:11]) translate([xl, fy_front - 0.06, fz0 + 16.51 + 2.54*i]) rotate([-90, 0, 0]) cylinder(d = 1.8, h = f_pcb + 0.12, $fn = 16);
}
module feather_dummy() { f_pcb_m(); f_mod_m(); f_usb_m(); f_jst_m(); f_parts_m(); }
module pouch_dummy(grow = 0) {     // the pouch at the sizes above (grow > 0: the pocket it sits in); foil body, protection board, leads end
  if (v5) {   // foil body, and the thinner taped end below it, flush with the foil's front face
    translate([pk_x0 - grow, pk_y0 - grow, pk_z0 + p5_tape_l - grow]) cube([p5_w + 2*grow, p5_t + 2*grow, p5_foil_l + 2*grow]);
    translate([pk_x0 - grow, pk_y0 - grow, pk_z0 - grow]) cube([p5_w + 2*grow, p5_tape_t + 2*grow, p5_tape_l + 2*grow]);
  } else
  translate([pk_x0 - grow, pk_y0 - grow, pk_z0 - grow]) cube([pouch_w + 2*grow, pouch_t + 2*grow, pouch_l + 2*grow]);
}
module pouch_pocket_dummy() pouch_dummy((v5 ? p5_clr : pouch_clr) - 0.01);   // the pouch grown by its clearance: it must touch nothing
module cell_dummy(d = cell_d, l = cell_l) { translate([cx, cy, cell_bot]) cylinder(d = d + cell_wrap, h = l + cell_wrap); }
module contacts_dummy(top = cell_top) {
  translate([pcx - con_w/2, cy - con_w/2, zbw1 - seat]) cube([con_w, con_w, con_t]);         // + plate, on the bottom wall
  translate([pcx, cy, zbw1 - seat + con_t - 0.01]) cylinder(d = 4.5, h = btn_h + 0.01, $fn = 24);
  translate([pcx + con_w/2 - 0.01, spy - 3.4, zbw1 - seat]) cube([dv0 - pcx - con_w/2 - 0.2, 3, con_t]);   // its solder tab
  translate([pcx - con_w/2, cy - con_w/2, ztw0 + seat - con_t]) cube([con_w, con_w, con_t]);  // spring base, under the top block
  translate([pcx, cy, top]) difference() { cylinder(d1 = 4.5, d2 = 7.5, h = ztw0 + seat - con_t - top, $fn = 24); translate([0, 0, -0.01]) cylinder(d1 = 3.3, d2 = 6.3, h = ztw0 + seat - con_t - top + 0.02, $fn = 24); }
  translate([pcx + con_w/2 - 0.01, sy0 + 0.4, ztw0 + seat - con_t]) cube([dv0 - pcx - con_w/2 - 0.2, 3, con_t]);   // its solder tab
}
module lock_pin() { translate([lock_x, sy1 - 6.5, lock_z]) rotate([-90, 0, 0]) cylinder(d = 1.75, h = D - sy1 + 6.5, $fn = 16); }
module cap_dummy() {
  if (v5) { translate([7.0, 8.0, z_BAT - 5.5]) cylinder(d = cap_d, h = cap_h, $fn = 32); for (dx = [-1.2, 1.2]) translate([7.0 + dx, 8.0, z_BAT + 5.5]) cylinder(d = 0.5, h = 2.5, $fn = 8); } else {
  translate([fx1 - 3.0 - cap_h, fy_front - 1.0 - cap_d/2, fz0 + 19.5]) rotate([0, 90, 0]) cylinder(d = cap_d, h = cap_h, $fn = 32);
  translate([fx1 - 3.0, fy_front - 2.6, fz0 + 20.5]) rotate([-90, 0, 0]) cylinder(d = 0.5, h = 2.5, $fn = 8);
  translate([fx1 - 3.0, fy_front - 2.6, fz0 + 18.5]) rotate([-90, 0, 0]) cylinder(d = 0.5, h = 2.5, $fn = 8);
  }
}

// ---------- inside the insert (insert coordinates: u from the lever end, v from the front face, w up from the can's bottom) ----------
// Sizes marked "photo" are scaled from the builder's photos (the USB socket's 7.5 mm width and the 35.4 mm can), good to about 1 mm.
// Sizes marked "guess" could not be seen and are only believable.
can_t  = 0.5;                    // steel thickness (guess)
sp_u0  = 30.0;  sp_t = 1.0;      // lighter board: its chip side is this far from the lever end (photo), board thickness (guess)
sp_v0  = 2.0;   sp_v1 = 10.0;    // board is 8 mm wide (photo)
sp_w0  = 1.0;   sp_w1 = 32.0;    // and 31 mm long (photo); the USB socket hangs 1 mm below it, flush with the can
chip_v = 6.5;   chip_w = 20.7;   // centre of the 8 bare pads (photo)
function leg_v(n) = n <= 4 ? chip_v + 1.905 - 1.27*(n - 1) : chip_v - 1.905 + 1.27*(n - 5);
function leg_w(n) = n <= 4 ? chip_w - 2.7 : chip_w + 2.7;
bp_v = 8.7;  bp_w = 25.2;        // B+ pad, where the red wire sits (photo)
bm_v = 9.3;  bm_w = 8.2;         // B- joint, where the black wire sits (photo)
pc_u0 = 0.7; pc_u1 = 28.7;       // pouch cell, 28 long (label), lying across the bottom
pc_v0 = 0.8; pc_v1 = 9.0;        // 8.2 thick (label)
pc_w0 = 0.8; pc_w1 = 13.8;       // 13 tall (label)
tab_l = 3.0;                     // its taped tab end, next to the board (guess)
coil_u0 = 12.0; coil_u1 = 27.0;  // coil block (photo, about 15 x 14.4, depth is a guess)
coil_v0 = 0.9;  coil_v1 = 9.4;
coil_w0 = 15.6; coil_w1 = 30.0;
function ic(p) = [ix0 + p[0], iy0 + fy + p[1], z_shelf + p[2]];
function icl(l) = [for (p = l) ic(p)];

// ---------- wires: [name, diameter, points]. Signal wires: 30 AWG silicone, 0.9 mm. Power wires: 26 AWG PVC, 1.3 mm ----------
yb = fy_back;  sg = 0.9;  pw = stock ? 0.9 : 1.3;   // power wires 4 and 5 (and the pouch leads): 26 AWG in the pouch version, about 3 A of arc current
ys = yb + 0.6;  yp = yb + 2.3;                             // lanes behind the board: signal near the board, power behind
zs = fz1 + 0.65;  zs2 = zs + 1.05;  zp = fz1 + 2.95;       // levels under the roof
chx = pouch ? dv0 - pouch_lane/2 : dv0 - 0.95;  chb = spy - 1.1;  chf = sy0 + 2.0;      // wire channels between the cell and the divider, back and front
function pad(x, z) = [[x, yb, z], [x, fy_front - 0.8, z]];
hu = hole_u;  hv = pouch ? top_d/2 : ins_d/2;   // the wires leave at the case's mid-depth, as in the can versions
// where each wire sits in the hole (offsets from its centre), and the height at which it turns toward the hole inside the can
ho = stock ? [[-0.25, -0.9], [0.6, -0.47], [-1.0, 0.1], [-0.35, 0.9], [0.6, 0.5]]
           : [[1.15, -0.35], [0.1, -1.15], [-0.95, -0.6], [-0.8, 0.65], [0.5, 0.85]];
hl = stock ? [1.0, 2.0, 3.0, 2.0, 1.0] : [2.0, 1.0, 3.0, 5.6, 4.2];
zl1 = stock ? zs : zs2;  zl2 = stock ? zs2 : zs;   // wires 1 and 2 cross under the roof at two levels
u4 = stock ? 27.8 : pouch ? 27.9 : 28.05;
v4 = pouch ? 6.8 : 8.5;   // pouch: wire 4 passes in front of the frame screw's tip
function hp(i, w) = [hu + ho[i][0], hv + ho[i][1] - fy, w];        // insert coordinates
function hc(i, z) = [ix0 + hu + ho[i][0], iy0 + hv + ho[i][1], z];   // case coordinates
jx = sp_u0 - 0.2;   // wire ends lie on the pads
d1v = leg_v(drive1_leg); d1w = leg_w(drive1_leg);  d2v = leg_v(drive2_leg); d2w = leg_w(drive2_leg);  lvv = leg_v(lever_leg); lvw = leg_w(lever_leg);
tx1 = fx1 - 5.8;  tx2 = fx1 - 6.9;  tx5 = fx1 - 6.3;       // trunks behind the board for the wires that end on the right-hand pad row
wires_all4 = [
  ["1", sg, concat(icl([[jx, d1v, d1w - 0.8], [28.9, d1v, d1w - 0.8], [28.0, 1.95, 20.3], [28.0, 1.95, hl[0]], hp(0, hl[0])]),
      [hc(0, zl1), [tx1, ys, zl1], [tx1, ys, z_A1], [xr - 0.65, ys, z_A1]], pad(xr, z_A1))],
  ["2", sg, concat(icl([[jx, d2v, d2w], [28.7, d2v, d2w], [28.0, 1.0, 21.5], [28.0, 1.0, hl[1]], hp(1, hl[1])]),
      [hc(1, zl2), [tx2, ys, zl2], [tx2, ys, z_A0], [xr - 0.65, ys, z_A0]], pad(xr, z_A0))],
  ["3", sg, concat(icl([[jx, lvv, lvw], [28.9, lvv - 0.4, lvw - 0.5], [28.9, 4.7, 14.8], [28.0, 2.9, 13.5], [28.0, 2.9, hl[2]], hp(2, hl[2])]),
      [hc(2, zp), [xl + 1.9, iy0 + hv + ho[2][1], zp], [xl + 1.9, iy0 + hv + ho[2][1], zs], [xl, ys, zs], [xl, ys, z_27]], pad(xl, z_27))],
  ["4", pw, concat(icl(concat([[jx, bp_v - 0.7, bp_w + 0.3]], pouch ? [[29.2, 6.4, 25.6]] : [], [[u4, v4, pouch ? 23.2 : 24.5], [u4, v4, hl[3]], hp(3, hl[3])])),
      [hc(3, zp), [ix0 + hu + ho[3][0] - 0.45, yb + 0.3, zp], [fx0 + 1.3, yb + 0.3, zp], [fx0 + 1.3, yp, zp], [fx0 + 1.3, yp, z_BAT]], pad(xl, z_BAT))],
  ["5", pw, concat(icl(concat([[jx, bm_v + 0.2, bm_w + 0.7], [28.6, 9.9, 8.0], [28.6, 9.9, hl[4]]], stock ? [] : [[28.6, 8.4, hl[4]]], [hp(4, hl[4])])),
      [hc(4, zp), [tx5, yp, zp], [tx5, yp, z_GND], [xr - 0.9, yp, z_GND]], pad(xr, z_GND))],
  // the cell leads end on the plain side of the board, soldered onto the BAT and GND pads beside wires 4 and 5
  ["bp", pw, concat(pouch ? [[pk_x0 + pouch_w/2 + 2.0, (pk_y0 + pk_y1)/2 + 1.0, pk_z1 + 0.8], [pk_x0 + pouch_w/2 + 2.0, (pk_y0 + pk_y1)/2 + 1.0, pk_z1 + 1.0], [chx, chb, pk_z1 + 1.0]] : [[chx, chb, zbw1 + 0.9]],
      [[chx, chb, z_BAT - 1.4], [xl - 0.2, yb + 0.7, z_BAT - 1.4]])],
  ["bm", pw, concat(pouch ? [[pk_x0 + pouch_w/2 - 2.0, (pk_y0 + pk_y1)/2 - 1.0, pk_z1 + 0.8], [pk_x0 + pouch_w/2 - 2.0, (pk_y0 + pk_y1)/2 - 1.0, pk_z1 + 1.0], [chx, chf, pk_z1 + 1.0]] : [[chx, chf, ztw0 - 0.9]],
      [[chx, chf, z_GND - 1.4], [dv1 - 0.6, yp, z_GND - 1.4], [xr - 0.9, yp, z_GND - 1.4], [xr - 0.1, yb + 0.7, z_GND - 1.4]])],
];
// ---------- v5 wires: every wire runs on the chip side and goes through its pad from the front. The joints sit behind the board, in slots through the plate ----------
zex = z_shelf - 2.0;
yfs = fy_front - 0.75;  yfp = fy_front - 0.95;       // front lanes, signal and power
ybk = spy + 0.55;                                    // back lane, in the plate's slots
tmy = pk_y0 + p5_tape_t/2;  zlead = pk_z0 - 2.2;     // the pouch leads leave the taped end's lower face
h1 = icl([[jx, d1v, d1w - 0.8], [28.9, d1v, d1w - 0.8], [28.0, 1.95, 20.3], [28.0, 1.95, hl[0]], hp(0, hl[0])]);
h2 = icl([[jx, d2v, d2w], [28.7, d2v, d2w], [28.0, 1.0, 21.5], [28.0, 1.0, hl[1]], hp(1, hl[1])]);
h3 = icl([[jx, lvv, lvw], [28.9, lvv - 0.4, lvw - 0.5], [28.9, 4.7, 14.8], [28.0, 2.9, 13.5], [28.0, 2.9, hl[2]], hp(2, hl[2])]);
h4 = icl([[jx, bp_v - 0.7, bp_w + 0.3], [29.2, 6.4, 25.6], [u4, v4, 23.2], [u4, v4, hl[3]], hp(3, hl[3])]);
h5 = icl([[jx, bm_v + 0.2, bm_w + 0.7], [28.6, 9.9, 8.0], [28.6, 9.9, hl[4]], [28.6, 8.4, hl[4]], hp(4, hl[4])]);
zcr3 = fz1 - 10.4;  zcr4 = fz1 - 12.2;               // wires 3 and 4 cross in front of the board, below the taped end
P3 = hc(2, 0);  P4 = hc(3, 0);
ldx = v6 ? ix0 - (p5_left_wall + p5_fit) : 0;   // v6: the insert sits this much to the right, so the three right-hand lanes follow it
wires_all5 = [
  ["1", sg, concat(h1, [hc(0, zex), [30.6 + ldx, 5.0, zex], [30.6 + ldx, 5.0, z_A1], [xr_s, 5.0, z_A1], [xr_s, ybk, z_A1]])],
  ["2", sg, concat(h2, [hc(1, zex - 1.4), [29.6 + ldx, 6.4, zex - 1.4], [29.6 + ldx, 6.4, z_A0], [xr_s, 6.4, z_A0], [xr_s, ybk, z_A0]])],
  ["5", pw, concat(h5, [hc(4, zex - 2.8), [30.2 + ldx, 7.8, zex - 2.8], [30.2 + ldx, 7.8, z_GND], [xr_s, 7.8, z_GND], [xr_s, ybk, z_GND]])],
  ["3", sg, concat(h3, [hc(2, zex), [P3[0], 5.0, zex], [P3[0], 5.0, zcr3], [13.6, 5.0, zcr3], [13.6, 5.0, z_27], [13.6, 10.5, z_27], [xl_s, 10.5, z_27], [xl_s, ybk, z_27]])],
  ["4", pw, concat(h4, [hc(3, zex - 4.2), [P4[0], 6.4, zex - 4.2], [P4[0], 6.4, zcr4], [12.4, 6.4, zcr4], [12.4, 6.4, z_BAT], [12.4, 9.4, z_BAT], [xl_s, 9.4, z_BAT], [xl_s, ybk, z_BAT]])],
  // pouch leads: red goes left, down the free strip and behind the board to the plain side of BAT. Black goes right in front of the module, down the right edge, and laps onto the front of the GND pad.
  ["bp", pw, [[pcx5 - 2, tmy, pk_z0 - 0.75], [pcx5 - 2, tmy, zlead], [10.9, 7.2, zlead], [10.9, 7.2, z_BAT - 1.9], [10.9, ybk + 0.1, z_BAT - 1.9], [xl_s - 1.4, ybk + 0.1, z_BAT - 1.9], [xl_s - 1.4, ybk + 0.1, z_BAT]]],
  ["bm", pw, [[pcx5 + 2, tmy, pk_z0 - 0.75], [pcx5 + 2, tmy, zlead], [pcx5 + 2, 3.3, zlead], [34.9, 3.3, zlead], [34.9, 3.3, z_GND - 1.5], [xr_s, 3.3, z_GND - 1.5], [xr_s, 10.6, z_GND - 1.5]]],
];
wires_all = v5 ? wires_all5 : wires_all4;
wires = [for (w = wires_all) if (!stock || len(w[0]) == 1) w];
function plen(p, i = 0) = i >= len(p) - 1 ? 0 : norm(p[i + 1] - p[i]) + plen(p, i + 1);
module tube(p, d) { for (i = [0:len(p) - 2]) hull() { translate(p[i]) sphere(d = d, $fn = wfn); translate(p[i + 1]) sphere(d = d, $fn = wfn); } }
module wire(n) { for (w = wires) if (w[0] == n) tube(w[2], w[1]); }
for (w = wires) echo(str("WIRE ", w[0], ": routed ", round(plen(w[2])), " mm, cut ", ceil((plen(w[2]) + slack)/5)*5, " mm"));

module lid_at(a) { translate([px, 0, pz]) rotate([0, -a, 0]) translate([-px, 0, -pz]) children(); }
module hinge_pin() { ycyl(0.875, -0.3, D + 0.3); }
module internals() {
  color([0.80, 0.82, 0.85]) insert_dummy(); color([0.12, 0.12, 0.14]) feather_dummy(); lock_pin();
  if (c10) { color([0.2, 0.5, 0.3]) cell_dummy(); color([0.8, 0.8, 0.7]) contacts_dummy(); }
  if (pouch) color([0.25, 0.45, 0.75]) pouch_dummy();
  color("orange") for (w = wires) tube(w[2], w[1]);
}

if (part == "body") body();
else if (part == "lid") translate([0, 0, H]) rotate([180, 0, 0]) lid();       // printed top-down
else if (part == "sled") translate([0, 0, sy1]) rotate([-90, 0, 0]) sled();   // printed back plate down
else if (part == "test") fit_test();
else if (part == "collar") translate([0, 0, -(Hb - p7_lip_d)]) collar();
else if (part == "mouth_test") translate([0, 0, -(Hb - 20)]) mouth_test();
else if (part == "assembly") { color([0.16, 0.17, 0.20]) { body(); lid(); } }
else if (part == "open") { color([0.16, 0.17, 0.20]) { body(); lid_at(lid_angle) lid(); } color([0.3, 0.32, 0.36]) sled(); internals(); }
else if (part == "exploded") { color([0.16, 0.17, 0.20]) { body(); translate([0, 0, 60]) lid(); } translate([0, -40, 0]) { color([0.3, 0.32, 0.36]) sled(); internals(); } }

// ---------- single pieces in place, for the viewer, pictures and checks ----------
if (part == "collar_raw") collar();
if (part == "body_raw") body();
if (part == "lid_raw") lid();
if (part == "sled_raw") sled();
if (part == "lid_open") lid_at(lid_angle) lid();
if (part == "hinge_pin") hinge_pin();
if (part == "insert") insert_dummy();
if (part == "f_pcb") f_pcb_m();
if (part == "f_mod") f_mod_m();
if (part == "f_usb") f_usb_m();
if (part == "f_jst") f_jst_m();
if (part == "f_parts") f_parts_m();
if (part == "f_pads") f_pads_m();
if (part == "feather") feather_dummy();
if (part == "lock_pin") lock_pin();
if (part == "cell") cell_dummy();
if (part == "frame") frame_env_m();
if (part == "frame_screw") frame_screw_m();
if (part == "pouch_cell") pouch_dummy();
if (part == "cell_max") cell_dummy(cell_dmax, cell_lmax);
if (part == "contacts") contacts_dummy();
if (part == "contacts_max") contacts_dummy(cell_bot + cell_lmax + cell_wrap);
if (part == "cap") cap_dummy();
if (part == "wires") for (w = wires) tube(w[2], w[1]);
for (w = wires) if (part == str("w", w[0])) tube(w[2], w[1]);

// ---------- inside the insert: stand-in parts for pictures and checks. See the notes at "inside the insert" for what is measured ----------
module ins() { translate([ix0, iy0, z_shelf]) children(); }
module ins_i() { translate([ix0, iy0 + fy, z_shelf]) children(); }   // inside the frame: moves with it
module bx(a, b) { translate(a) cube(b - a); }
module can_m() if (!pouch) ins() difference() {
  linear_extrude(ins_h) rr2(ins_w, ins_d, 1.2);
  translate([can_t, can_t, can_t]) linear_extrude(ins_h) rr2(ins_w - 2*can_t, ins_d - 2*can_t, 0.8);
  translate([hu, hv, -1]) cylinder(d = hd, h = 3, $fn = 32);                       // the hole you drill
  translate([29.0, hv, -1]) cylinder(d = 1.0, h = 3, $fn = 16);                    // charge-light hole (photo)
  hull() for (u = [31.4, 33.5]) for (v = [2.5, 9.5]) translate([u, v, -1]) cylinder(d = 1.0, h = 3, $fn = 16);   // USB opening (photo)
}
tw = ins_w;  td = ins_d;  tt = 3.2;   // the top plate's flange (can versions)
// v5: the chrome top as a stepped profile (scaled from the builder's top view and the earlier photos): flange, chimney in the middle, lever stub on the hinge side, low block on the far side
module top_steps_m() {
  cube([top_w, top_d, 3.2]);                                                         // flange
  translate([7.6, 0.6, 3.0]) cube([16.8, top_d - 1.2, top_h - 3.0]);                  // chimney
  translate([1.0, 3.0, 3.0]) cube([5.4, top_d - 6.0, 2.0]);                            // lever base
  translate([25.4, 1.2, 3.0]) hull() { cube([9, top_d - 2.4, 6]); translate([2, 0, 0]) cube([5, top_d - 2.4, 11.5]); }   // low block
  hull() { translate([3.2, 3.4, 6.4]) rotate([-90, 0, 0]) cylinder(d = 2.8, h = 5.2, $fn = 24); translate([3.9, 3.4, 15.4]) rotate([-90, 0, 0]) cylinder(d = 4.4, h = 5.2, $fn = 24); }   // lever
}
module ins_top_env_m() ins() translate([0, 0, ins_top_z]) {
  if (v5) top_steps_m(); else if (pouch) cube([top_w, top_d, top_h]); else {
  linear_extrude(tt) rr2(tw, td, 1.2);
  bx([7.6, 0.6, tt - 0.2], [24.4, ins_d - 0.6, top_h]);
  bx([1.0, 3, tt - 0.2], [6.4, ins_d - 3, 5.0]);
  translate([25.4, 1.2, tt - 0.2]) hull() { cube([9, ins_d - 2.4, 6]); translate([2, 0, 0]) cube([5, ins_d - 2.4, 11.5]); }
  }
}
// pouch: the board and the coil run on up through the flange, so they are cut out of it
module ins_top_m() difference() {
  if (pouch) ins_top_env_m(); else ins_top_raw_m();
  if (pouch) { s_pcb_m(); s_usb_m(); s_t1_m(); s_t2_m(); s_res_m(); s_chg_m(); s_pass_m(); s_led_m(); coil_m(); coilwires_m(); }
}
module ins_top_raw_m() ins() translate([0, 0, ins_top_z]) {
  difference() { linear_extrude(tt) rr2(tw, td, 1.2); bx([8.2, 1.2, -1], [23.8, 10.8, 5]); }
  difference() {
    bx([7.6, 0.6, 3], [24.4, ins_d - 0.6, top_h]);
    bx([8.2, 1.2, 2], [23.8, ins_d - 1.2, top_h + 1]);
    for (i = [0:2]) for (j = [0:1]) translate([10.6 + i*5.4, -1, 7.5 + j*5.6]) rotate([-90, 0, 0]) cylinder(d = 2.4, h = ins_d + 2);
  }
  bx([1.0, 3, 3], [6.4, ins_d - 3, 5.0]);
  translate([25.4, 1.2, 3]) hull() { cube([9, ins_d - 2.4, 6]); translate([2, 0, 0]) cube([5, ins_d - 2.4, 11.5]); }
}
module lever_m() ins() translate([0, 0, ins_top_z]) {
  hull() { translate([3.2, 3.4, 6.4]) rotate([-90, 0, 0]) cylinder(d = 2.8, h = 5.2, $fn = 24); translate([3.9, 3.4, 15.4]) rotate([-90, 0, 0]) cylinder(d = 4.4, h = 5.2, $fn = 24); }
  translate([3.2, 2.6, 6.4]) rotate([-90, 0, 0]) cylinder(d = 1.2, h = 6.8, $fn = 16);
}
el = [[13, 3.6, 1.1, 0.8], [19, 3.6, -1.1, 0.8], [13, 8.4, 1.1, -0.8], [19, 8.4, -1.1, -0.8]];
module ceram_m() ins() for (e = el) translate([e[0], e[1], ins_top_z - 0.4]) cylinder(d = 2.4, h = 8.4, $fn = 20);
module electrodes_m() ins() for (e = el) hull() { translate([e[0], e[1], ins_top_z + 7.5]) sphere(d = 0.9, $fn = 12); translate([e[0] + e[2], e[1] + e[3], ins_top_z + 12.5]) sphere(d = 0.9, $fn = 12); }
module hv_m() ins() if (!pouch) for (e = el) tube([[e[0], e[1], coil_w1 - 0.5], [e[0], e[1], ins_h - 0.3]], 1.0);
module chassis_m() difference() { intersection() { chassis_old_m(); if (pouch) frame_env_m(); } if (v5) pouch_pocket_dummy(); }   // v5: the old chassis has no wall where the pouch lies (assumption)
module chassis_old_m() ins_i() difference() {
  union() {
    bx([0.75, 0.75, 0.7], [27.2, 11.25, 33.3]);
    bx([27.19, 0.75, 32.2], [34.65, 11.25, 33.3]);                 // bar over the board's top end
    bx([33.8, 0.75, 6.0], [34.65, 11.25, 33.3]);                   // end wall outside the transistors
    bx([29.9, 0.75, 6.0], [33.81, 2.0, 32.21]);  bx([29.9, 10.0, 6.0], [33.81, 11.25, 32.21]);   // cheeks holding the board's edges
    translate([28.4, 0.75, 30.7]) rotate([-90, 0, 0]) cylinder(d = 2.4, h = 4.5, $fn = 24);     // the little post seen in the photos
    bx([27.19, 0.75, 30.2], [28.4, 2.2, 32.21]);
  }
  bx([0.4, 0.4, 0.4], [27.3, 9.1, 14.2]);                       // battery pocket, open to the front
  bx([coil_u0 - 0.2, 0.4, coil_w0 - 0.2], [27.3, coil_v1 + 0.2, coil_w1 + 0.2]);   // coil pocket
  translate([28.4, 0, 30.7]) rotate([-90, 0, 0]) cylinder(d = 1.0, h = 6, $fn = 16);
  translate([0, 6, 22]) rotate([0, 90, 0]) cylinder(d = 1.2, h = 3, $fn = 16);
  bx([33.5, 2.5, 9.6], [35, 9.5, 18.6]);  bx([33.5, 2.5, 23.3], [35, 9.5, 31.3]);   // windows over the two transistors
  for (e = el) translate([e[0], e[1], coil_w1]) cylinder(d = 1.6, h = 5, $fn = 16);
}
module coil_m() ins_i() difference() {
  bx([coil_u0, coil_v0, coil_w0], [coil_u1, coil_v1, coil_w1]);
  for (u = [14.2, 20.4]) bx([u, coil_v0 - 1, 18.5], [u + 4.4, coil_v0 + 1.2, 27]);
}
module coil_wind_m() ins_i() for (u = [16.4, 22.6]) intersection() { translate([u, 3.0, 19]) cylinder(d = 4.0, h = 7.5, $fn = 28); bx([u - 2.1, coil_v0 + 0.1, 18.6], [u + 2.1, coil_v0 + 1.15, 26.9]); }
cw_l = [[[27.25, 3.0, 27.0], [28.5, 3.4, 27.0], [29.8, 3.8, 25.8]], [[27.25, 2.6, 19.0], [28.6, 2.9, 16.0], [29.8, 3.8, 13.6]],
        [[27.25, 6.0, 28.0], [29.8, 5.6, 29.0]], [[27.25, 7.2, 28.4], [29.8, 6.8, 29.6]]];
module coilwires_m() ins_i() for (c = cw_l) tube(c, 0.35);
// lighter board. Side A (transistors) faces the can's end, side B (chip pads) faces the battery
module s_pcb_m() ins_i() bx([sp_u0, sp_v0, sp_w0], [sp_u0 + sp_t, sp_v1, sp_w1]);
module s_usb_m() ins_i() difference() { bx([31, 2.25, v5 ? -p5_stub : 0], [33.7, 9.75, 5.6]); bx([31.4, 2.6, v5 ? -p5_stub - 1 : -1], [33.3, 9.4, 4.5]); }
module dpak(w) { ua = sp_u0 + sp_t;
  bx([ua, 2.75, w], [ua + 2.3, 9.25, w + 6.1]);  bx([ua, 3.3, w + 6.1], [ua + 0.5, 8.7, w + 7.3]);
  for (v = [3.32, 7.88]) bx([ua, v, w - 2.8], [ua + 0.6, v + 0.8, w + 0.01]);  bx([ua, 5.6, w - 0.8], [ua + 0.6, 6.4, w + 0.01]); }
t1_w = 23.8;  t2_w = 10.1;
module s_t1_m() ins_i() dpak(t1_w);
module s_t2_m() ins_i() dpak(t2_w);
module s_res_m() ins_i() for (w = [t1_w - 1.8, t2_w - 1.8]) for (v = [5.15, 6.45]) bx([sp_u0 + sp_t, v - 0.4, w - 0.8], [sp_u0 + sp_t + 0.45, v + 0.4, w + 0.8]);
module s_chg_m() ins_i() { bx([28.9, 5.0, 6.2], [sp_u0, 7.9, 7.8]); for (v = [5.5, 6.45, 7.4]) { bx([29.75, v - 0.2, 5.3], [sp_u0, v + 0.2, 6.21]); bx([29.75, v - 0.2, 7.79], [sp_u0, v + 0.2, 8.7]); } }
module s_pass_m() ins_i() for (v = [8.3, 6.4, 4.4]) bx([29.4, v - 0.45, 2.2], [sp_u0, v + 0.45, 3.9]);
module s_led_m() ins_i() bx([29.4, 5.6, 1.2], [sp_u0, 7.2, 2.0]);
module spad(n) bx([sp_u0 - 0.08, leg_v(n) - 0.32, leg_w(n) - 0.8], [sp_u0 + 0.01, leg_v(n) + 0.32, leg_w(n) + 0.8]);
module s_pad_d1_m() ins_i() spad(drive1_leg);
module s_pad_d2_m() ins_i() spad(drive2_leg);
module s_pad_lev_m() ins_i() spad(lever_leg);
module s_pads_free_m() ins_i() for (n = [1:8]) if (n != drive1_leg && n != drive2_leg && n != lever_leg) spad(n);
module s_coilpads_m() ins_i() for (w = [25.8, 13.6]) bx([sp_u0 - 0.08, 3.1, w - 0.7], [sp_u0 + 0.01, 4.5, w + 0.7]);
module s_bplus_m() ins_i() bx([sp_u0 - 0.08, 7.5, bp_w - 1.0], [sp_u0 + 0.01, 9.9, bp_w + 1.0]);
module s_bminus_m() ins_i() bx([sp_u0 - 0.08, 8.7, bm_w - 0.8], [sp_u0 + 0.01, 9.9, bm_w + 1.4]);
// original pouch cell (JY 821328), its taped tab end and its two wires
module pouch_m() ins() hull() for (w = [pc_w0 + 4.1, pc_w1 - 4.1]) translate([pc_u0, (pc_v0 + pc_v1)/2, w]) rotate([0, 90, 0]) cylinder(r = 4.1, h = pc_u1 - tab_l - pc_u0, $fn = 40);
module pouch_tab_m() ins() bx([pc_u1 - tab_l - 0.01, 3.4, 4.5], [pc_u1, 7.4, 11.5]);
red_l = [[pc_u1 - 0.1, 6.6, 10.5], [29.25, 9.9, 12.0], [29.2, 9.9, 24.2], [jx, bp_v + 0.5, bp_w]];
blk_l = [[pc_u1 - 0.1, 6.0, 5.0], [29.2, 8.5, 5.2], [jx, bm_v, bm_w - 0.2]];
module w_red_m() ins() tube(red_l, 1.2);
module w_blk_m() ins() tube(blk_l, 1.2);
module blob(p, d) translate(p) scale([0.6, 1, 1]) sphere(d = d, $fn = 14);
module joints_s_m() { for (w = wires) if (len(w[0]) == 1) blob(w[2][0] + [0.12, 0, 0], w[1] + 0.7);
  if (stock) ins() { blob(red_l[3] + [0.12, 0, 0], 1.8); blob(blk_l[2] + [0.12, 0, 0], 1.8); } }
module joints_f_m() { for (w = wires) if (len(w[0]) == 1) translate(w[2][len(w[2]) - 1] + [0, 0.1, 0]) scale([1, 0.7, 1]) sphere(d = 1.9, $fn = 14);
  for (w = wires) if (len(w[0]) == 2) translate(w[2][len(w[2]) - 1]) scale([1, 0.7, 1]) sphere(d = 2.0, $fn = 14); }

if (part == "can") can_m();
if (part == "ins_top") ins_top_m();
if (part == "lever") lever_m();
if (part == "ceram") ceram_m();
if (part == "electrodes") electrodes_m();
if (part == "hv") hv_m();
if (part == "chassis") chassis_m();
if (part == "coil") coil_m();
if (part == "coil_wind") coil_wind_m();
if (part == "coilwires") coilwires_m();
if (part == "s_pcb") s_pcb_m();
if (part == "s_usb") s_usb_m();
if (part == "s_t1") s_t1_m();
if (part == "s_t2") s_t2_m();
if (part == "s_res") s_res_m();
if (part == "s_chg") s_chg_m();
if (part == "s_pass") s_pass_m();
if (part == "s_led") s_led_m();
if (part == "s_pad_d1") s_pad_d1_m();
if (part == "s_pad_d2") s_pad_d2_m();
if (part == "s_pad_lev") s_pad_lev_m();
if (part == "s_pads_free") s_pads_free_m();
if (part == "s_coilpads") s_coilpads_m();
if (part == "s_bplus") s_bplus_m();
if (part == "s_bminus") s_bminus_m();
if (part == "pouch") pouch_m();
if (part == "pouch_tab") pouch_tab_m();
if (part == "w_red") w_red_m();
if (part == "w_blk") w_blk_m();
if (part == "joints_s") joints_s_m();
if (part == "joints_f") joints_f_m();
if (part == "s_board_all") { s_pcb_m(); s_usb_m(); s_t1_m(); s_t2_m(); s_res_m(); s_chg_m(); s_pass_m(); s_led_m(); }
if (part == "pouch_all") { pouch_m(); pouch_tab_m(); }
if (part == "can_top") { can_m(); ins_top_m(); }
