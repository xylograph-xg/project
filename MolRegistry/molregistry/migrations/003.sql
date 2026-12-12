ALTER TABLE properties RENAME TO properties_v2;
CREATE TABLE properties(id INTEGER PRIMARY KEY, molecule_id TEXT NOT NULL REFERENCES molecules, name TEXT NOT NULL, value REAL NOT NULL, unit TEXT NOT NULL, kind TEXT NOT NULL, condition_id INTEGER REFERENCES conditions, source INTEGER REFERENCES sources, locator TEXT NOT NULL, status TEXT NOT NULL, state_label TEXT NOT NULL DEFAULT '', UNIQUE(molecule_id,name,value,unit,kind,condition_id,source,locator,state_label));
INSERT INTO properties SELECT id,molecule_id,name,value,unit,kind,condition_id,source,locator,status,coalesce(state_label,'') FROM properties_v2;
DROP TABLE properties_v2;
