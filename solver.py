"""Bounded, adaptive crafting policy search. All rates are model estimates."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import json
import math
import random

ARMOUR = {"Body Armours", "Helmets", "Boots", "Gloves", "Shields", "Bucklers",
          "Crest Shields", "Targes", "Tower Shields", "Foci"}
JEWELLERY = {"Rings", "Amulets", "Belts"}
SIDES = ("prefix", "suffix")
PRIORITIES = ("chance", "cost", "safe")
FLOORS = {"Orb of Transmutation": (0, 44, 70), "Orb of Augmentation": (0, 44, 70),
          "Regal Orb": (0, 35, 50), "Exalted Orb": (0, 35, 50), "Chaos Orb": (0, 35, 50)}
OMENS = {"Exalted Orb": "Exaltation",
         "Orb of Annulment": "Annulment", "Chaos Orb": "Erasure",
         "Essence": "Crystallisation", "Bone": "Necromancy"}


def omen(side, kind):
    return "Omen of " + ("Sinistral" if side == "prefix" else "Dextral") + " " + OMENS[kind]


@lru_cache(maxsize=1)
def essence_data():
    path = Path(__file__).parent / "data" / "essences.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def _weight(m, tags):
    return next((value for tag, value in m["weights"] if tag in tags), 0)


def _family(m):
    return m["side"], m["source"], m["family"]


def mod_options(base, keys, catalog):
    """Return only base-compatible modifiers plus any keys needed to explain an import."""
    if base not in catalog["bases"]:
        raise ValueError("Select a supported equipment base.")
    item = catalog["bases"][base]
    tags = set(item["tags"]) | {"default"}
    choices, essences, levels = {}, {}, defaultdict(set)
    for key, m in catalog["mods"].items():
        if m["side"] not in SIDES:
            continue
        w = _weight(m, tags)
        if w > 0 and m["source"] != "essence":
            choices[key] = dict(m, weight=w, eligible=True)
            levels[_family(m)].add(m["level"])
    for m in choices.values():
        m["tier"] = 1 + sum(n > m["level"] for n in levels[_family(m)])
    for name, types in essence_data().items():
        variants = types.get(item["category"], [])
        valid = []
        for k in variants if isinstance(variants, list) else [variants]:
            m = catalog["mods"].get(k)
            if m and m["source"] == "essence" and m["side"] in SIDES:
                choices[k] = dict(m, weight=0, eligible=True)
            if k in choices:
                valid.append(k)
                choices[k].setdefault("essences", []).append(name)
        if valid:
            essences[name] = sorted(set(valid))
    for key in keys:
        if key not in choices and key in catalog["mods"]:
            choices[key] = dict(catalog["mods"][key], weight=0, eligible=False)
    return {"mods": choices, "essences": essences, "version": catalog.get("version", "")}


@dataclass(slots=True)
class Plan:
    chance: float
    spend: float
    risk: float
    unknown: frozenset
    action: tuple
    branches: tuple
    depth: int


DONE = Plan(1., 0., 0., frozenset(), (), (), 0)


def _score(plan, objective, replacement=0., value=None):
    # A missing quote must never be used as a free currency.
    amount = ((plan.spend + replacement) / plan.chance if value is None
              else plan.spend - value * plan.chance)
    cost = (bool(plan.unknown), amount if not plan.unknown else 0.)
    if objective == "safe":
        return round(plan.risk, 13), -plan.chance, *cost, plan.depth, len(plan.action)
    if objective == "cost":
        return *cost, -plan.chance, plan.risk, plan.depth, len(plan.action)
    return -plan.chance, plan.risk, *cost, plan.depth, len(plan.action)


def solve(payload, catalog):
    current, target = payload["current"], payload["target"]
    base = current["base"]
    if base not in catalog["bases"] or target["base"] != base:
        raise ValueError("Use the same equipment base on both sides. Crafting cannot change the base.")
    if current.get("corrupted") or current.get("mirrored"):
        raise ValueError("Corrupted or mirrored starting items cannot use these crafting methods.")
    level = int(current["level"])
    rarity = current["rarity"]
    if not 1 <= level <= 100 or rarity not in {"normal", "magic", "rare"}:
        raise ValueError("Check the starting item level and rarity.")
    start = current["mods"]
    wanted = [m for m in target["mods"] if m.get("enabled", True)]
    if not wanted:
        raise ValueError("Choose at least one target affix.")
    if len(start) > 6 or len(wanted) > 6:
        raise ValueError("Review the affixes. Equipment has up to six explicit modifiers.")
    if any(not m.get("key") for m in start + wanted):
        raise ValueError("Resolve or remove the unidentified modifiers first.")
    data = mod_options(base, [m["key"] for m in start + wanted], catalog)
    db, essences = data["mods"], data["essences"]
    if any(m["key"] not in db for m in start + wanted):
        raise ValueError("A modifier is missing from the data. Select a replacement.")
    cat = catalog["bases"][base]["category"]
    bone = "Rib" if cat in ARMOUR else "Collarbone" if cat in JEWELLERY else "Jawbone"
    notes = []
    if level != target.get("level"):
        notes.append(f"Starting item level {level} controls eligibility. Target export level {target.get('level')} is for reference.")
    flags = payload.get("settings", {})
    replacement = float(flags.get("replacement",0))
    if not math.isfinite(replacement) or not 0 <= replacement <= 1e9:
        raise ValueError("Enter a nonnegative replacement cost in Exalted Orbs.")
    prices = {k:float(v) for k,v in payload.get("prices", {}).items()
              if isinstance(v,(float,int)) and math.isfinite(v) and v > 0}
    advanced = flags.get("advanced", True)
    enhanced = flags.get("enhanced", True)
    trials = max(1000, min(100000, int(flags.get("trials", 10000))))
    goal = tuple(m["key"] for m in wanted)
    initial = frozenset(m["key"] for m in start)
    needed = int(flags.get("needed", 0)) or len(goal)
    if not 1 <= needed <= len(goal):
        raise ValueError("Choose a valid number of matches.")
    locked = {m["key"] for m in start if m.get("fractured")}
    protected = {m["key"] for m in start if m.get("protect")}
    desecrated = {m["key"] for m in start if m.get("desecrated")}
    desecrated.update(k for k,m in db.items() if m["source"] == "abyss")
    if len(locked) > 1 or len(initial & desecrated) > 1:
        raise ValueError("Check fracture and desecration flags. Only one of each is supported.")
    if len(initial) != len(start) or len(set(goal)) != len(wanted):
        raise ValueError("A modifier is listed twice. Remove the duplicate.")
    groups = {k: frozenset(m["groups"] or [k]) for k,m in db.items()}
    sides = {k:m["side"] for k,m in db.items()}
    def check(keys, cap, label):
        occupied = set()
        counts = Counter(sides[k] for k in keys)
        if any(n > cap for n in counts.values()):
            raise ValueError(f"{label} allows {cap} prefix and {cap} suffix slots. Review rarity and affixes.")
        for k in keys:
            if groups[k] & occupied:
                raise ValueError(f"{label} contains conflicting mod groups. Check {db[k]['text']}.")
            occupied.update(groups[k])
    check(initial, {"normal":0,"magic":1,"rare":3}[rarity], "Starting item")
    check(goal, 3, "Target")
    if any(not db[k]["eligible"] for k in initial):
        raise ValueError("A starting modifier is not in the pool for this base. Check the base and imported modifiers.")
    if any("Fractured item:" in s for s in current.get("warnings",[])) and not locked:
        raise ValueError("Mark the fractured modifier before planning.")
    crafted_start = {m["key"] for m in start if m.get("crafted") or db[m["key"]]["source"]=="essence"}
    if len(crafted_start) > 1:
        raise ValueError("Multiple crafted modifiers require a special exception. Only one is supported.")
    accepted = {}
    for spec in wanted:
        k = spec["key"]
        m = db[k]
        if not m["eligible"]:
            continue
        for j, trial in db.items():
            if not trial["eligible"]:
                continue
            if j == k or (not spec.get("exact") and _family(trial) == _family(m)
                          and groups[k] == groups[j] and trial["tier"] <= m["tier"]):
                accepted[j] = k
    # Coalesce winning tiers into one key. Groups and side are identical.
    # Whittling is offered only while the exact levels of every mod are known.
    def matches(held):
        return frozenset(accepted[k] for k in held if k in accepted)
    hits = matches(initial)
    if len(hits) >= needed and not flags.get("fracture"):
        return dict(routes=[], complete=True, hits=sorted(hits), warnings=notes, states=1)
    normal = {k:m for k,m in db.items() if m["source"]=="normal" and m["weight"] and m["level"]<=level}
    abyss = {k:m for k,m in db.items() if m["source"]=="abyss" and m["weight"]
             and (m["level"]<=level or flags.get("lowAbyss"))}
    forced = {k for vals in essences.values() for k in vals} if advanced else set()
    achievable = set(hits) | {accepted[k] for k in (set(normal) | (set(abyss) if advanced else set()) | forced) if k in accepted}
    for k in goal:
        if k in achievable:
            continue
        m = db[k]
        reason = "unsupported source or base"
        if not advanced and m["source"] != "normal":
            reason = "advanced crafting is off"
        elif m["level"] > level:
            reason = f"listed level {m['level']} exceeds ilvl {level}"
            if m["source"]=="abyss":
                reason += ". Options includes an experimental Preserved bone level exception"
        notes.append(f"{m['text']} — {reason}.")
    if len(achievable) < needed:
        return dict(routes=[], hits=sorted(hits), warnings=notes, states=0,
                    reason="Too few eligible targets under these settings. Change the base, tiers or required count.")
    if len(set(goal)&desecrated)>1 and needed==len(goal):
        raise ValueError("Only one desecrated affix can be present.")
    if any(k in desecrated for k in goal):
        notes.append("Desecration estimates assume one eligible exclusive choice per reveal. Which side is offered, the other Well of Souls options and actual weights can change the odds.")
    if any(m["source"]=="abyss" and m["level"]>target.get("level",100) for m in map(db.get,goal)):
        notes.append("A desecrated target exceeds the exported item level. " +
                     ("Experimental Preserved bone level bypass is on." if flags.get("lowAbyss") else
                      "The model applies the listed level conservatively. Options can relax this for Preserved bones."))
    highest = defaultdict(int)
    for m in normal.values():
        highest[_family(m)] = max(highest[_family(m)], m["level"])
    weighted = [(k,m["weight"],max(m["level"],100 if highest[_family(m)]==m["level"] else 0))
                for k,m in normal.items()]
    fallback = sum(m.get("weightSource") != "community" for m in normal.values())
    notes.append(f"{len(normal)} regular tiers in the starting pool. {fallback} use equal fallback weights. Other weights use older community estimates.")
    # Each transition is progress, a rarity upgrade or removal of a non-goal mod.
    # Misses end this attempt. Re-importing the result starts a new search.
    @lru_cache(None)
    def pool(held, cap):
        blocked = frozenset().union(*(groups[k] for k in held))
        free = {s for s in SIDES if sum(sides[k]==s for k in held)<cap}
        sums = defaultdict(Counter)
        totals = Counter()
        for key,w,floor in weighted:
            side = sides[key]
            if side not in free or groups[key] & blocked:
                continue
            for minimum in (0,35,44,50,70):
                if minimum>floor:
                    continue
                totals[side,minimum] += w
                if key in accepted:
                    sums[side,minimum][accepted[key]] += w
        return blocked, free, sums, totals

    def rolls(held, cap, side, minimum):
        _,_,sums,totals = pool(held,cap)
        selected = (side,) if side else SIDES
        total = sum(totals[s,minimum] for s in selected)
        if total:
            for s in selected:
                for k,w in sums[s,minimum].items():
                    yield k,w/total

    def grades(kind):
        for idx,m in enumerate(FLOORS[kind]):
            if idx and (not enhanced or m>level):
                continue
            yield ("","Greater ","Perfect ")[idx]+kind, m

    def sides_for(kind):
        yield "", ()
        if advanced and kind in OMENS:
            for side in SIDES:
                yield side,(omen(side,kind),)

    def forced_roll(held, options):
        blocked,free,_,_ = pool(held,3)
        # Skip a blocked variant lottery rather than assume automatic retargeting.
        if all(sides[k] in free and not groups[k]&blocked for k in options):
            for k in options:
                if k in accepted:
                    yield accepted[k],1/len(options)

    magic_forces, rare_forces = [], []
    if advanced:
        for name,options in essences.items():
            if not any(k in accepted for k in options):
                continue
            (rare_forces if name.startswith("Perfect ") else magic_forces).append((name,options))

    def actions(held, stage, crafted):
        # Alchemy overwrites a magic item. Never offer that if it would erase
        # a match, a user-protected mod, or alter an existing fracture.
        if (stage in {"normal","magic"} and needed >= 4 and not matches(held)
                and not (held & (protected | locked)) and flags.get("alchemy",True)):
            distribution = {frozenset(): 1.}
            for _ in range(4):
                new = Counter()
                for partial, mass in distribution.items():
                    for k, prob in rolls(partial,3,"",0):
                        new[partial | {k}] += mass*prob
                distribution = new
            yield ("Orb of Alchemy",),0,[(mass,keys,"rare","",tuple(sorted(keys)))
                                           for keys,mass in distribution.items()]
        if stage == "normal":
            kinds = ("Orb of Transmutation",)
        elif stage == "magic":
            kinds = ("Orb of Augmentation","Regal Orb") if len(held)<2 else ("Regal Orb",)
        else:
            kinds = ("Exalted Orb",) if len(held)<6 else ()
        for kind in kinds:
            nextstage = "magic" if kind in ("Orb of Transmutation","Orb of Augmentation") else "rare"
            for name,minimum in grades(kind):
                for side,extras in sides_for(kind):
                    yield (name,)+extras,0,[(p,held|{k},nextstage,"",k) for k,p in
                                            rolls(held,1 if nextstage=="magic" else 3,side,minimum)]
        if stage == "magic" and not crafted:
            for name,options in magic_forces:
                yield (name,),0,[(p,held|{k},"rare","",k) for k,p in forced_roll(held,options)]
        if stage == "rare" and advanced and len(held)<6 and not held&desecrated:
            blocked,free,_,_ = pool(held,3)
            available = {k:m["weight"] for k,m in abyss.items()
                         if sides[k] in free and not groups[k]&blocked}
            modes = list(sides_for("Bone"))
            if bone != "Rib":
                modes += [(lich,("Omen of the "+title,)) for lich,title in
                          [("Kurgal","Blackblooded"),("Amanamu","Liege"),("Ulaman","Sovereign")]]
            for mode,extras in modes:
                pool_a = {k:w for k,w in available.items() if not mode or mode==sides[k] or mode in k}
                total = sum(pool_a.values())
                good = Counter()
                for k,w in pool_a.items():
                    if k in accepted:
                        good[accepted[k]] += w/total
                if good:
                    use = ("Preserved "+bone,)+extras
                    yield use,0,[(p,held|{k},"rare","",k) for k,p in good.items()]
                    yield use+("Omen of Abyssal Echoes",),0,[
                        (p*(2-sum(good.values())),held|{k},"rare","",k) for k,p in good.items()]
        if stage == "normal":
            return
        existing = matches(held)
        removable = held - locked
        unwanted = sorted(k for k in removable if k not in accepted and k not in protected)
        if not unwanted:
            return
        outstanding = set(goal) - existing
        # A useful clear frees a side, conflict group or the single desecration slot.
        blocking = set()
        for k in unwanted:
            if any((groups[k]&groups[j]) or (k in desecrated and j in desecrated)
                   or (sides[j]==sides[k] and sum(sides[x]==sides[k] for x in held)
                       +sum(sides[x]==sides[k] for x in outstanding)>3) for j in outstanding):
                blocking.add(k)
        for kind in ("Orb of Annulment","Chaos Orb","Essence"):
            if kind != "Orb of Annulment" and stage != "rare":
                continue
            if kind=="Essence" and (not rare_forces or crafted):
                continue
            if kind=="Orb of Annulment" and not blocking:
                continue
            modes = [(extra,sorted(k for k in removable if not s or sides[k]==s)) for s,extra in sides_for(kind)]
            if advanced and kind=="Chaos Orb" and held<=initial:
                floor = min(db[k]["level"] for k in removable)
                modes.append((("Omen of Whittling",),sorted(k for k in removable if db[k]["level"]==floor)))
            if advanced and kind=="Orb of Annulment" and held&desecrated:
                modes.append((("Omen of Light",),sorted(removable&desecrated)))
            for extras,picks in modes:
                if not picks or protected.intersection(picks):
                    continue
                risk = sum(k in accepted for k in picks)/len(picks)
                if kind=="Orb of Annulment":
                    yield (kind,)+extras,risk,[(1/len(picks),held-{lost},stage,lost,"")
                                              for lost in picks if lost in blocking]
                    continue
                options = grades(kind) if kind=="Chaos Orb" else rare_forces
                for name,spec in options:
                    branches=[]
                    for lost in picks:
                        if lost not in unwanted:
                            continue
                        remaining = held-{lost}
                        outcomes = rolls(remaining,3,"",spec) if kind=="Chaos Orb" else forced_roll(remaining,spec)
                        for k,p in outcomes:
                            branches.append((p/len(picks),remaining|{k},"rare",lost,k))
                    yield (name,)+extras,risk,branches

    explored = 0
    truncated = False
    value = None
    @lru_cache(None)
    def best(held, stage, crafted):
        nonlocal explored, truncated
        if len(matches(held)) >= needed:
            return (DONE,)*3
        if explored >= 1800:
            truncated = True
            return (None,)*3
        explored += 1
        # Check whether fixed affixes leave enough room for a solution.
        permanent = (held & (locked|protected)) | {k for k in held if k in accepted}
        occupied = frozenset().union(*(groups[k] for k in permanent))
        potential = len(matches(held))
        for side in SIDES:
            open_slots = 3-sum(sides[k]==side for k in permanent)
            potential += min(open_slots,sum(sides[k]==side and not groups[k]&occupied
                                            for k in achievable if k not in matches(held)))
        if potential < needed:
            return (None,)*3
        pick = [None]*3
        for action,risk,branches in actions(held,stage,crafted):
            if not branches:
                continue
            cost = sum(prices.get(c,0) for c in action)
            missing = frozenset(c for c in action if c not in prices)
            # A preserved Essence affix occupies the single crafted slot.
            branches = [(p,lost,added,best(next_held,next_stage,
                        added if action[0] in essences else ("" if lost==crafted or action[0]=="Orb of Alchemy" else crafted)))
                        for p,next_held,next_stage,lost,added in branches]
            # A refinement pass needs only the cost policy.
            for idx in (range(3) if value is None else (1,)):
                obj = PRIORITIES[idx]
                live = tuple((p,lost,added,children[idx]) for p,lost,added,children in branches if children[idx])
                if not live:
                    continue
                odds = min(1.,sum(p*child.chance for p,_,_,child in live))
                spend = cost + sum(p*child.spend for p,_,_,child in live)
                damage = min(1., risk+sum(p*child.risk for p,_,_,child in live))
                unquoted = missing.union(*(child.unknown for _,_,_,child in live))
                candidate = Plan(odds,spend,damage,unquoted,action,live,1+max(b[3].depth for b in live))
                if pick[idx] is None or _score(candidate,obj,replacement,value)<_score(pick[idx],obj,replacement,value):
                    pick[idx] = candidate
        return tuple(pick)

    fracture = flags.get("fracture","")
    if fracture:
        fracturable = sorted(initial-desecrated)
        if locked or rarity!="rare" or len(fracturable)<4 or fracture not in fracturable:
            raise ValueError("Fracturing needs a rare item, no prior fracture and at least four fracturable modifiers.")
        locked.add(fracture)
    first_craft = next(iter(crafted_start),"")
    choices = best(initial,rarity,first_craft)
    # Minimise (spend+B)/success - B, where B replaces a failed starting item.
    # Refine the cost policy by solving spend - value*success at each state,
    # including the effect of earlier spend. Bound work on large rare items.
    states = explored
    overhead = ((replacement+prices.get("Fracturing Orb",0))*len(fracturable)
                if fracture else replacement)
    if choices[1] and not choices[1].unknown and not truncated:
        for _ in range(5 if states<=500 else 2):
            old = choices[1]
            value = (old.spend + overhead)/old.chance
            best.cache_clear()
            explored = 0
            new = best(initial,rarity,first_craft)[1]
            if not new or new.unknown or (new.spend+overhead)/new.chance >= value-1e-9:
                break
            choices = choices[0], new, choices[2]
    explored = states
    if truncated:
        notes.append("State limit reached. Plans cover only the branches explored.")
    if not prices:
        notes.append("No market snapshot. Cost ranking falls back to chance. Unpriced steps are never counted as free.")
    if advanced and any(len(vals)>1 for name,vals in rare_forces+magic_forces):
        notes.append("Essences with several eligible outcomes use an equal split. Only one crafted modifier is allowed.")
    if not any(choices):
        message = "No supported route. Check blocked groups, protected affixes and remaining slots."
        if rarity in {"normal","magic"}:
            message += (" This search requires a wanted mod on each upgrade. You can start from a rare instead. "
                        "An Orb of Alchemy rerolls the item to four modifiers and discards existing magic mods. Re-import that result.")
        return dict(routes=[],hits=sorted(hits),warnings=notes,states=explored,reason=message)
    if any(q and q.action==("Orb of Alchemy",) for q in choices):
        notes.append("Alchemy counts only attempts where all four rolls are useful. It overwrites existing magic modifiers.")
    if fracture:
        p = 1/len(fracturable)
        orb = "Fracturing Orb"
        choices = tuple(Plan(p*q.chance,prices.get(orb,0)+p*q.spend,p*q.risk,
                         q.unknown.union([] if orb in prices else [orb]),(orb,),((p,"",fracture,q),),
                         1+q.depth) if q else None for q in choices)
        notes.append("A wrong fracture locks a different affix permanently. That outcome ends this attempt.")
    def export(plan):
        steps=[]
        node=plan
        while node.action:
            branches=sorted(node.branches,key=lambda b: (-b[0]*b[3].chance,b[1],b[2]))
            chance=min(1.,sum(b[0] for b in branches))
            single=sum(prices[x] for x in node.action) if all(x in prices for x in node.action) else None
            steps.append(dict(currency=node.action, price=single, progress=chance,
                              choices=[dict(prob=p,remove=lost,add=gain) for p,lost,gain,_ in branches],
                              risk=max(0.,node.risk-sum(b[0]*b[3].risk for b in branches))))
            node=branches[0][3]
        # Sample the full branching policy, not repeated tests of its final probability.
        rng=random.Random()
        wins=0
        for _ in range(trials):
            node=plan
            while node.action:
                draw=rng.random()
                for p,_,_,child in node.branches:
                    draw -= p
                    if draw<0:
                        node=child
                        break
                else:
                    break
            if not node.action:
                wins+=1
        return dict(chance=plan.chance,risk=plan.risk,steps=steps,unknown=sorted(plan.unknown),
                    attempt=None if plan.unknown else plan.spend,
                    expected=None if plan.unknown else (plan.spend+(1-plan.chance)*replacement)/plan.chance,
                    replacement=replacement, trials=trials,wins=wins)
    routes=[dict(priority=priority,**export(plan)) for priority,plan in zip(PRIORITIES,choices) if plan]
    pool.cache_clear()
    best.cache_clear()
    return dict(routes=routes,warnings=notes,states=explored,hits=sorted(hits))

