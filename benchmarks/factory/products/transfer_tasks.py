"""Additional paired tasks for 3.13.1. Run as a script from the repository root."""

import sys

from cases import CASES, Product, javascript

TRANSFER = {
    "licenses": Product(
        "saas",
        "Calculate peak simultaneous workspace licenses from a reservation export. Python standard library, no input mutation.",
        {
            "windows.py": "periods(rows,team) takes a list of (workspace,start,end) tuples with integer times. Return a list of (start,end) pairs for this team in input order. Ignore reversed and empty intervals. Preserve duplicates.",
            "seats.py": "peak(rows,team) uses windows.periods. Return the maximum number of concurrent reservations. The start is included, the end excluded. Return 0 if there are no reservations.",
        },
        """from seats import peak
assert peak([("a",1,4),("a",3,5)],"a")==2""",
        """from windows import periods
from seats import peak
rows=[("A",2,4),("A",0,2),("A",2,4),("A",2,2),("A",4,2),("B",-3,5),("A",-1,1)]
copy=rows[:]
assert periods(rows,"A")==[(2,4),(0,2),(2,4),(-1,1)]
assert peak(rows,"A")==2 and peak(rows,"B")==1 and peak(rows,"C")==0
assert peak([("x",-10**12,0),("x",-4,1),("x",0,10**12)],"x")==2
assert rows==copy""",
    ),
    "shortcuts": javascript(
        "mobile",
        "Restore an app's shortcut bar after installed tools change. Do not mutate inputs.",
        {
            "pins.mjs": "export visible(saved,installed) returning the saved string IDs that are still installed, in first saved order with no duplicates. Both inputs are arrays of strings.",
            "launcher.mjs": "export launch(saved,installed,active,limit) using visible. Show up to limit saved IDs, then fill free slots from installed in installed order. No duplicates. Return {ids,selected} where selected is active if shown, else the first shown ID or null. limit is a nonnegative integer.",
        },
        """import {launch} from './launcher.mjs';
assert.deepEqual(launch(['b'],['a','b'],'b',2),{ids:['b','a'],selected:'b'});""",
        """import {visible} from './pins.mjs'; import {launch} from './launcher.mjs';
const a=Object.freeze(['x','b','c','b','a']),b=Object.freeze(['a','a','b','c','d']);
assert.deepEqual(visible(a,b),['b','c','a']);
assert.deepEqual(launch(a,b,'a',2),{ids:['b','c'],selected:'b'});
assert.deepEqual(launch(a,b,'a',0),{ids:[],selected:null});
assert.deepEqual(launch([],b,'c',5),{ids:['a','b','c','d'],selected:'c'});
assert.deepEqual(launch(a,[],'x',1),{ids:[],selected:null});""",
    ),
    "maze": javascript(
        "game",
        "Check whether a goal is reachable on a tile map. No input mutation. A map is a rectangular array of strings with '.' for floor and '#' for wall. Coordinates are [x,y], starting at [0,0] in the upper left.",
        {
            "tiles.mjs": "export exits(map,point) giving adjacent floor coordinates in order north, east, south, west. Do not wrap. point is always on floor.",
            "route.mjs": "export steps(map,start,goal) using exits. Return the minimum number of moves between the given floor tiles or -1 if unreachable.",
        },
        """import {steps} from './route.mjs';
assert.equal(steps(['...','...'],[0,0],[2,1]),3);""",
        """import {steps} from './route.mjs'; import {exits} from './tiles.mjs';
const m=Object.freeze(['.#..','.#.#','....']);
assert.deepEqual(exits(m,[2,0]),[[3,0],[2,1]]);
assert.deepEqual(exits(['...','...','...'],[1,1]),[[1,0],[2,1],[1,2],[0,1]]);
assert.equal(steps(m,Object.freeze([0,0]),[3,0]),7);
assert.equal(steps(['..#..','..#..'],[0,0],[4,0]),-1);
assert.equal(steps(['.'],[0,0],[0,0]),0);""",
    ),
    "frontier": Product(
        "research",
        "Report the accuracy and runtime tradeoff of inference configurations. Python standard library, no input mutation. Rows are (name,accuracy,latency) tuples with unique names.",
        {
            "dominance.py": "dominates(a,b) returns True if configuration a has at least as high accuracy and at most as much latency as b, with a strict improvement in at least one of these metrics. Otherwise return False.",
            "selection.py": "frontier(rows) uses dominance.dominates. Return the list of names of all rows that no other row dominates, in original order. Keep distinct configurations with equal metrics if neither is dominated.",
        },
        """from selection import frontier
assert frontier([("x",5,4),("y",6,3)])==["y"]""",
        """from dominance import dominates
from selection import frontier
rows=[("z",6,5),("f",4,1),("a",6,5),("h",7,7),("k",6,6),("p",3,1)]
copy=rows[:]
assert dominates(rows[0],rows[2]) is False
assert dominates(rows[0],rows[4]) is True
assert dominates(rows[1],rows[-1]) is True
assert frontier(rows)==["z","f","a","h"] and frontier([])==[]
assert rows==copy""",
    ),
    "buckets": Product(
        "science",
        "Audit calibration of a binary classifier in ten bins. Python standard library, no input mutation.",
        {
            "calibration.py": "bins(rows) takes a list of (probability,label) pairs. Probabilities are floats from 0 to 1 inclusive, labels 0 or 1. Group by probability in left-closed tenths numbered 0 through 9, with 1.0 included in bin 9. Return a dict of nonempty bin numbers to (count,sum_of_probabilities,sum_of_labels).",
            "quality.py": "error(rows) uses calibration.bins. Return the weighted mean over nonempty bins of the absolute difference between mean probability and observed positive fraction. Weight by row count. No rounding. Return None for no rows.",
        },
        """from quality import error
assert abs(error([(0.25,1)])-0.75)<1e-9""",
        """from calibration import bins
from quality import error
rows=[(0.0,0),(0.1,1),(0.9,0),(1.0,1),(0.9,1)]
copy=rows[:]
assert bins(rows)=={0:(1,0.0,0),1:(1,0.1,1),9:(3,2.8,2)}
assert abs(error(rows)-0.34)<1e-9
assert abs(error([(0.5,1),(0.5,0)]))<1e-9
assert error([]) is None and rows==copy""",
    ),
    "gallery": Product(
        "custom",
        "Reconstruct exhibit locations in a museum at a given integer timestamp. Python standard library, no input mutation.",
        {
            "movement.py": "locations(events,at) takes a list of (time,object_id,room) tuples in arbitrary order. Return a dict mapping each object seen by time at (inclusive) to its latest room by event time. For ties the last listed event wins. Keep None rooms, meaning in storage.",
            "inventory.py": "rooms(events,at) uses movement.locations. Return a dict of occupied room names to sorted lists of object IDs. Exclude objects in storage. All names and IDs are strings.",
        },
        """from inventory import rooms
assert rooms([(2,'pot','A')],2)=={'A':['pot']}""",
        """from movement import locations
from inventory import rooms
events=[(5,'z','Blue'),(2,'a','Red'),(1,'z','Red'),(5,'a',None),(4,'w','Blue'),(7,'x','Red'),(5,'w','Red'),(5,'w','Blue')]
copy=events[:]
assert locations(events,5)=={'z':'Blue','a':None,'w':'Blue'}
assert rooms(events,5)=={'Blue':['w','z']}
assert rooms(events,1)=={'Red':['z']} and rooms(events,0)=={}
assert events==copy""",
    ),
    "captions": javascript(
        "custom",
        "Prepare multilingual video captions for a playback overlay. Times are integer milliseconds. Each cue is {start,end,text}. Do not mutate inputs.",
        {
            "cues.mjs": "export active(cues,ms) returning the active cue objects at ms in input order. A cue includes start and excludes end.",
            "overlay.mjs": "export lines(cues,ms) using active. Return an array of active caption texts ordered by increasing start, preserving input order for ties. Trim outer whitespace, discard blanks and keep only the first occurrence of each trimmed text.",
        },
        """import {lines} from './overlay.mjs';
assert.deepEqual(lines([{start:1,end:3,text:'Hi'}],2),['Hi']);""",
        """import {active} from './cues.mjs'; import {lines} from './overlay.mjs';
const c=Object.freeze([[3,8,' B '],[1,5,'猫'],[0,3,'old'],[1,6,'A'],[2,9,' B'],[3,4,'   '],[5,5,'x']].map(([start,end,text])=>Object.freeze({start,end,text})));
assert.deepEqual(active(c,3),[c[0],c[1],c[3],c[4],c[5]]);
assert.deepEqual(lines(c,3),['猫','A','B']);
assert.deepEqual(lines(c,5),['A','B']);assert.deepEqual(lines(c,9),[]);""",
    ),
    "freight": Product(
        "custom",
        "Plan freight loading without splitting parcels. Python standard library, no input mutation. Parcel weights and capacity are positive integers.",
        {
            "pallet.py": "pack(weights,capacity) scans the list in order. Add each weight to the current pallet if it fits, else close it and start the next. Return a list of nonempty pallets, each a list of weights. Raise ValueError if any parcel exceeds capacity.",
            "dispatch.py": "manifest(weights,capacity) uses pallet.pack. Return a list of (parcel_count,unused_capacity) tuples for each pallet in order. Propagate ValueError.",
        },
        """from dispatch import manifest
assert manifest([2,3],5)==[(2,0)]""",
        """from pallet import pack
from dispatch import manifest
w=[4,2,1,5,1]
assert pack(w,5)==[[4],[2,1],[5],[1]]
assert manifest(w,5)==[(1,1),(2,2),(1,0),(1,4)] and manifest([],5)==[]
assert w==[4,2,1,5,1]
for f in (pack,manifest):
 try: f([1,6],5)
 except ValueError: pass
 else: raise AssertionError('oversized item accepted')""",
    ),
}


if __name__ == "__main__":
    from compare import main

    CASES.update(TRANSFER)
    if len(sys.argv) == 2:
        sys.argv.extend(TRANSFER)
    main()
