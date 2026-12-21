from copy import deepcopy
import re
import math
import sys
import json
import pathlib

_root = pathlib.Path(__file__).parent.parent
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    _root = _ap.APP_ROOT
    _data_root = _ap.DATA_ROOT
else:
    _data_root = _root
sys.path.insert(1, str(_root))

from engine.dice import down_round, weibull, cone
from engine.combat import takeDmg, rollDice, _parse_range_ft, monster_weapon_average, monster_weapon_damage
from engine.utils import dprint
from model.weapon import WeaponNew
from model.actor import Actor
from model.srd_scores import combat_scores

class Monster(Actor):
    is_player = False

    def __init__(self, name, ac, health, speed, modDict, weaponList, size, spells, spellMod, multiAttack, legRes = 0, legAction = [0, ''], Image = None, *, spellbook=None):
        self.name = name
        self.Image = Image
        dprint(Image)
        self.ac = ac
        self.health = health
        self.maxHealth = health
        self.speed = speed
        self.modDict = modDict
        self.weaponList = weaponList
        self.size = size
        self.spells = {}
        self.initSpells ={}
        if spells and spellbook is None:
            spellbook = load_spellbook()
        for spell in spells.keys():
            # Handle both formats: {"spell": count} and {"spell": [count, dict]}
            if isinstance(spells[spell], list):
                # Already in [count, dict] format from JSON
                self.spells[spell] = spells[spell]
                self.initSpells[spell] = spells[spell]
            else:
                # Simple count format, need to add spell details
                self.spells[spell] = [spells[spell], deepcopy(spellbook[spell])]
                self.initSpells[spell] = deepcopy(self.spells[spell])
        
        self.multiAttack = multiAttack 
        self.cc = [] # if cc'ed will be length 3 and in format ['spellLvl', 'modToRoll', dcToBeat]
        self.initMod = down_round((self.modDict['Dexterity']-10)/2)
        self.spellAttackMod = spellMod
        self.spellDC = 8 + self.spellAttackMod
        self.legRes = legRes
        self.maxLegRes = legRes
        self.legActions = legAction[0]
        self.maxLegActions = legAction[0]
        self.legActionWeapon = legAction[1]
        self.reaction = 1
        self.alive = 1
        self.status = []
        self.deathSaves = {'fail': [], 'pass': []}
        self.twoAttacks = 0
        self.hasAction = True
        self.hasBonusAction = True
        self.AvgdmgCalc()

    def AvgdmgCalc(self):
        dmgTypes = ['Acid', 'Bludgeoning', 'Cold', 'Fire', 'Force', 'Lightning', 'Necrotic', 'Piercing', 'Poison', 'Psychic', 'Radiant', 'Slashing', 'Thunder']
        conditionsList = ['Blinded','Charmed','Deafened', 'Frightened','Grappled','Incapacitated','Invisible','Paralyzed','Petrified','Poisoned','Prone','Restrained', 'Stunned','Unconscious','Exhausted']
        spellDmg = 0
        maxDmg = 0
        turnInfo = {}
        for spell in self.spells.keys():
            avgDmg = 0
            dice = self.spells[spell][1]['dice']
            effect = self.spells[spell][1]['effect']
            area = self.spells[spell][1]['area']
            if self.spells[spell][1]['combat'] != 'y':
                continue
            if effect in dmgTypes:
                for di in dice:
                    diceCount = int(re.findall(r'\d+', di)[0])

                    diceDmg = int(re.findall(r'\d+', di)[1])
                    avgDmg += 0.5 + diceCount * diceDmg / 2
            if effect in conditionsList:
                avgDmg = 20
            if area != '':
                match area:
                    case str(x) if 'sphere' in x:
                        radius = int(re.findall(r'\d+', area)[0])
                        area = math.pi * radius*radius
                        party = 4
                        
                    case str(x) if 'line' in x:
                        length = int(re.findall(r'\d+', area)[0])
                        area = length * 5
                        party = math.sqrt(4) # assume lay out party in square and single line can only hit one line in square

                    case str(x) if 'square' in x:
                        width = int(re.findall(r'\d+', area)[0])
                        area = width * width
                        party = 4
                    
                    case str(x) if 'cone' in x:
                        width = int(re.findall(r'\d+', area)[0])
                        area = cone(width)
                        party = 4

                ##dprint(area)
                ratio =  area / 25*party
                percentHit = weibull(ratio)
                ##dprint(percentHit)
                totalHit = down_round(party * percentHit)
                ##dprint(totalHit)
                avgDmg = totalHit * avgDmg 

                ##dprint(spell)
                ##dprint(totalDmg)
            area = self.spells[spell][1]['area']
            if area == '':
                area = 0
            else:
                area = int(re.findall(r'\d+', area)[0])
            spellRange = _parse_range_ft(self.spells[spell][1]['range']) + area
            turnInfo[spell] = [avgDmg, spellRange, self.spells[spell][0]]
            ##dprint(spell, self.spells[spell][0],  spellRange)
            if avgDmg >= maxDmg:
                maxDmg = avgDmg
            spellDmg += avgDmg
        ##dprint(maxDmg)
        
        meleeMaxDmg = 0
        rangedMaxDmg = 0
        weaponChoices = {}
        for weap in self.weaponList:
            avgDmg = 0
            if weap.name in self.multiAttack.keys():
                attackTimes = self.multiAttack[weap.name]
            else:
                attackTimes = 1
            avgDmg = attackTimes * monster_weapon_average(weap)
            match weap.attackType:
                case 'Ranged':
                    if avgDmg >= rangedMaxDmg:
                        rangedMaxDmg = avgDmg
                        weaponChoices[weap.name] = rangedMaxDmg
                case 'Melee':
                    if avgDmg >= meleeMaxDmg:
                        meleeMaxDmg = avgDmg
                        weaponChoices[weap.name] = meleeMaxDmg
            turnInfo[weap.name] = [avgDmg, weap.range, 9999]
        ##dprint(turnInfo)
        moreInfo = []
        for turn in turnInfo.keys():
            turns = turnInfo[turn][2]
            turnRange = turnInfo[turn][1]
            turnDmg = turnInfo[turn][0]
            if turns >= 10:
                turn = 10
            tenTurnDmg = turns*turnDmg
            moreInfo.append([tenTurnDmg, turnRange])
        totalDmg = sum([x[0] for x in moreInfo])
        optimalRange = 0
        for info in moreInfo:
            rangeFactor = (info[0]/totalDmg)*info[1]
            optimalRange += rangeFactor
        self.optRange = int(optimalRange/5)
        #dprint(self.optRange)

        return {'Melee': meleeMaxDmg, 'Ranged': rangedMaxDmg, 'Ranged Spell': maxDmg}
    
    def defineSpellSlots(self):
        '''' checked
        defines spellslots based on inputs.
            can be used to reset used spellslots

        '''
        dprint("Called ", self.name, " defineSpellSlots")
        self.spells = self.initSpells
        self.legActions = self.maxLegActions
        self.alive = 1
        #self.initialTotalSlots = sum(self.spellSlots.values())
    
    def takeLegAction(self, m):
        ''' double checked
        Turn decider function for legendary action
        '''
        dprint("In legendary actions")
        map = m
        if self in map.enemy:
            enemyList = [ list(map.arrayCenters).index(i) for i in map.arrayCenters.keys() if map.arrayCenters[i] != '' and map.arrayCenters[i] not in map.enemy]
        
        if self in map.party:
            enemyList = [ list(map.arrayCenters).index(i) for i in map.arrayCenters.keys() if map.arrayCenters[i] != '' and map.arrayCenters[i] not in map.party]
        
        myIndex = [list(map.arrayCenters).index(i) for i in map.arrayCenters.keys() if map.arrayCenters[i] == self][0]
        #dprint(list(map.arrayCenters)[myIndex])
        closest = 999
        distance = []
        for index in enemyList:
            dist = map.distanceCalc(myIndex, index)
            distance.append(dist)
            if dist <= closest:
                closest = dist
                toAttack = map.arrayCenters[list(map.arrayCenters)[index]]

        minDist = min(distance)
        target = map.arrayCenters[list(map.arrayCenters)[enemyList[distance.index(minDist)]]]
        
        maxDmg = 0
        attackTimes = 1
        for weap in self.legActionWeapon:
            avgDmg = 0
            ##dprint(int((int(weap.range) + int(self.speed))/5), minDist)
            if int(minDist) > int((int(weap.range) )/5):
               
                ##dprint('not within range')
                continue
           
            
            
            avgDmg = attackTimes * monster_weapon_average(weap)
            if maxDmg < avgDmg:
                maxDmg = avgDmg
                attackWith = weap
        if maxDmg == 0:
            return
        rollToHit = [x + int(attackWith.attackMod) for x in rollDice(attackTimes, 20)]
        ##dprint(rollToHit)
        ##dprint(target.name, target.ac)
        hits = sum([1 for x in rollToHit if x >= int(target.ac)])
        ##dprint(hits)
        dmg = sum(monster_weapon_damage(attackWith, map) for _ in range(hits))
        ##dprint(dmg)
        ##dprint(target.health)
        #target.health -= dmg
        
        takeDmg(self, target, dmg, map)
        self.legActions -= 1
        dprint(self.legActions, " = num leg actions")
        ##dprint(self.name,'is doing a weapon attack and is doing', dmg, 'to', target.name, 'and they are now at', target.health)

        
        

class MonsterDump:
    def __init__(self, obj, path):
        
        try:
            with open(path + "\\monsters.json", "r", encoding='utf-8') as file:
                monsters = json.load(file)
        except FileNotFoundError:
            dprint('path failed to load characters')
            pass
        #dprint(monsters)
        newList = []
        for weap in obj.weaponList:
            newList.append(weap.__dict__)
        legList = []
        for weap in obj.legActionWeapon:
            legList.append(weap.__dict__)

        obj.weaponList = newList
        obj.legActionWeapon = legList
        jsonObj = json.dumps(obj.__dict__)
        test = json.loads(jsonObj)
        del test["maxLegActions"]
        del test["initTF"]
        del test["initSpells"]
        del test["cc"]
        del test["initMod"]
        del test["spellDC"]
        del test["maxLegRes"]
        test["legActions"] = [test["legActions"], test["legActionWeapon"]]
        del test["legActionWeapon"]
        del test['reaction']
        del test['optRange']
        
        name = test['name']
        del test['name']
        monsters[name] = test
        
        with open(path + "monsters.json", "w", encoding='utf-8') as file:
            json.dump(monsters, file, indent = 4)
        

def load_spellbook():
    with (_data_root / "spells" / "spellList.json").open(encoding="utf-8") as file:
        return json.load(file)


def catalog_records(data):
    """Accept both the editor's legacy export formats and flat catalogs."""
    if isinstance(data, dict) and "monsters" in data:
        data = data["monsters"]
    if isinstance(data, list):
        return {record.get("name", f"monster_{i}"): record for i, record in enumerate(data)}
    if not isinstance(data, dict):
        raise ValueError("Expected a monster catalog")
    return data


def _weapon(record):
    fields = {key: record[key] for key in WeaponNew.__dataclass_fields__}
    # Some legacy editors stored a single die as a number.
    for key in ("diceCount", "diceType"):
        if isinstance(fields[key], int):
            fields[key] = [fields[key]]
    if not fields["diceType"] or len(fields["diceCount"]) != len(fields["diceType"]):
        raise ValueError("Check weapon damage dice")
    return WeaponNew(**fields)


def monster_from_record(name, record, spellbook=None):
    """Construct an independent actor without altering the source or guessing stats."""
    if not isinstance(record, dict):
        raise ValueError("Expected a monster record")
    data = deepcopy(record)
    missing = [k for k in ("ac", "speed", "modDict", "size") if k not in data]
    if "hp" not in data and "health" not in data:
        missing.append("hp")
    if "weaponList" not in data and not data.get("spells"):
        missing.append("weapons")
    if missing:
        raise ValueError("Missing " + ", ".join(missing))
    hp = data.get("hp", data.get("health"))
    if not isinstance(hp, int) or hp <= 0:
        raise ValueError("Enter positive hit points")
    weapons = [_weapon(w) for w in data.get("weaponList", [])]
    count, actions = data.get("legActions", [0, []])
    if isinstance(actions, str):
        actions = [actions] if actions else []
    # The editor stores weapon names, older imports embed weapon records.
    by_name = {w.name: w for w in weapons}
    legendary = [deepcopy(by_name[w]) if isinstance(w, str) else _weapon(w) for w in actions]
    actor = Monster(
        name=name, ac=data["ac"], health=hp, speed=data["speed"],
        modDict=combat_scores(name, data), weaponList=weapons, size=data["size"],
        spells=data.get("spells", {}), multiAttack=data.get("multiAttack", {}),
        spellMod=data.get("spellAttackMod", 0), legRes=data.get("legRes", 0),
        legAction=[count, legendary], Image=data.get("image", data.get("Image")),
        spellbook=spellbook,
    )
    from engine import defenses
    from model.srd_scores import restore_weapons
    restore_weapons(actor,name,data)
    defenses.prepare(actor, name, data)
    return actor


RECORD_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError)


def catalog_errors(records):
    """Exercise the same construction path used when starting combat."""
    errors = {}
    spellbook = load_spellbook()
    for name, record in records.items():
        try:
            monster_from_record(name, record, spellbook)
        except RECORD_ERRORS as exc:
            errors[name] = str(exc)
    return errors


def createMonsterList(nameList, path):
    with (pathlib.Path(path) / "monsters.json").open(encoding="utf-8") as file:
        monsters = catalog_records(json.load(file))
    actors = []
    errors = {}
    spellbook = load_spellbook()
    for name in nameList:
        if name not in monsters:
            errors[name] = "Unknown monster"
            continue
        try:
            actors.append(monster_from_record(name, monsters[name], spellbook))
        except RECORD_ERRORS as exc:
            errors[name] = str(exc)
    if errors:
        raise ValueError("\n".join(f"{name}: {reason}" for name, reason in errors.items()))
    return actors
