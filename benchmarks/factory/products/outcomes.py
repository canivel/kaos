"""Bounded local comparison of implementation from identical public requirements."""
import sys

from cases import CASES, Product, javascript

OUTCOMES = {
    "credits": Product(
        "saas", "Reconcile team credits without billing retries twice. Pure Python functions.",
        {
            "batches.py": "unique(rows, team) takes a list of [team, event, delta] lists. Keep the first integer delta per event for this team in arrival order. Ignore bool and non-integer deltas before deduplication. Return a list of deltas.",
            "wallet.py": "balance(rows,team,start) uses batches.unique. Apply each delta in turn to a nonnegative integer start, clamping to zero after each change. Return the final integer. Do not modify inputs.",
        },
        """from wallet import balance
assert balance([['a',1,3],['a',1,1]],'a',4)==7""",
        """from wallet import balance
from batches import unique
r=[['b',1,20],['a',1,False],['a',1,-5],['a',1,6],['a',3,2.0],['a',3,2],['a',4,0]]
assert unique(r,'a')==[-5,2,0] and balance(r,'a',1)==2
assert balance(r,'c',9)==9 and balance(r,'b',1)==21 and len(r)==7
assert balance([['x',2,-3],['x',1,5],['x',3,-1]],'x',1)==4""",
    ),
    "respawn": javascript(
        "game", "Rebuild a multiplayer leaderboard after reconnect from a sparse score feed.",
        {
            "events.mjs": "export points(feed) taking rows [playerId,revision,score]. Player IDs are strings. Keep the highest integer revision per player, last row wins ties. Return [playerId,score] pairs in first appearance order. Scores are integers.",
            "podium.mjs": "export podium(feed,limit) using points. Return player IDs sorted by descending score, then first appearance. Include all players tied at the last place within limit, a nonnegative integer. Zero gives []. Do not mutate the feed.",
        },
        """import {podium} from './podium.mjs';
assert.deepEqual(podium([['a',1,1],['b',1,3]],1),['b']);""",
        """import {points} from './events.mjs';import {podium} from './podium.mjs';
const f=Object.freeze([['z',3,9],['d',1,1],['b',1,6],['d',2,6],['z',2,0],['a',1,7],['a',1,-1]].map(Object.freeze));
assert.deepEqual(points(f),[['z',9],['d',6],['b',6],['a',-1]]);
assert.deepEqual(podium(f,2),['z','d','b']);assert.deepEqual(podium(f,0),[]);
assert.deepEqual(podium([],3),[]);assert.deepEqual(podium(f,5),['z','d','b','a']);""",
    ),
    "lags": Product(
        "science", "Prevent future observations from leaking into a prediction feature. Pure Python.",
        {
            "history.py": "known(rows,at) takes rows [sample,observed,available,value], all integers. Keep only rows whose observed time is strictly before at and available time is at most at. Per sample retain the last eligible row in input order. Return retained values ordered by ascending sample.",
            "feature.py": "median(rows,at) uses history.known, returning the numeric median of retained values or None if empty. Do not mutate inputs.",
        },
        """from feature import median
assert median([[1,1,2,3],[2,2,3,5]],5)==4""",
        """from feature import median
from history import known
r=[[3,1,2,9],[1,1,3,-1],[2,3,3,0],[3,1,4,55],[2,0,2,8],[2,0,2,1]]
assert known(r,3)==[-1,1,9] and median(r,3)==1
assert median(r,2)==1 and median(r,1) is None and median([],2) is None
assert known(r,4)==[-1,1,55] and r[0]==[3,1,2,9]""",
    ),
    "undo": javascript(
        "mobile", "Restore a mobile editor history across a restart.",
        {
            "edits.mjs": "export history(actions) where actions are strings. Start with empty text and empty undo and redo stacks. '+' followed by text appends the suffix, saving previous text and clearing redo. Ignore an empty append. '<' undoes and '>' redoes if possible. Ignore other strings. Return [currentText,undoDepth,redoDepth].",
            "toolbar.mjs": "export buttons(actions) using history. Return the list of enabled buttons in order 'save' when current text is nonempty, 'undo' when undoDepth is positive, 'redo' when redoDepth is positive. Do not mutate input.",
        },
        """import {buttons} from './toolbar.mjs';assert.deepEqual(buttons(['+a']),['save','undo']);""",
        """import {buttons} from './toolbar.mjs';import {history} from './edits.mjs';
const a=Object.freeze(['<','+ab','+c','<','+','ignore']);
assert.deepEqual(history(a),['ab',1,1]);assert.deepEqual(buttons(a),['save','undo','redo']);
assert.deepEqual(buttons(['+q','<']),['redo']);assert.deepEqual(buttons([]),[]);
assert.deepEqual(history([...a,'+d','>']),['abd',2,0]);assert.deepEqual(history([...a,'>','<','<','>']),['ab',1,1]);""",
    ),
}

if __name__ == "__main__":
    import compare

    CASES.update(OUTCOMES)
    compare.LIMIT = 12
    compare.SECONDS = 180
    if len(sys.argv) == 2:
        sys.argv.extend([*OUTCOMES, "--arms", "adaptive", "opencode", "openhands"])
    compare.main()
