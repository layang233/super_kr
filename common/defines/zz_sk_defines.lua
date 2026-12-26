-- Super KR defines override: double civilian factory construction output per day.
-- Vanilla NProduction.BASE_FACTORY_SPEED is 4; 8 makes each civilian factory assigned to construction contribute twice as much.
NDefines.NProduction.BASE_FACTORY_SPEED = 8
-- The game interpolates factory output between BASE_FACTORY_SPEED (no energy) and
-- POWERED_FACTORY_SPEED (full energy). Vanilla powered output is 5, so leaving it at 5
-- caps the doubled 8 back to 5 once coal supplies power; raise it to 10 to keep 2x at full power too.
NDefines.NProduction.POWERED_FACTORY_SPEED = 10

-- States hold 25 base shared slots plus 50 industry-tech slots (industry.txt: +40% per level, 5 levels).
-- Industrialization state upgrades add up to 12 extra slots on top, so keep headroom for 75 + 12.
NDefines.NBuildings.MAX_SHARED_SLOTS = 90

-- Halve the AI's wanted air force to cut late-game lag (vanilla: 1, 20, 100, 0.50).
NDefines.NAI.WANTED_LAND_PLANES_PER_BASE_CAPACITY_FACTOR = 0.5
NDefines.NAI.WANTED_LAND_PLANES_PER_DIVISION = 10
NDefines.NAI.WANTED_LAND_PLANES_TOTAL_MAX_PER_DIVISION = 50
NDefines.NAI.AI_WANTED_LAND_BASED_PLANES_FACTOR = 0.25
