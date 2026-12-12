CREATE TABLE external_ids(locator TEXT NOT NULL, external_id TEXT NOT NULL, molecule_id TEXT NOT NULL REFERENCES molecules, source INTEGER REFERENCES sources, UNIQUE(locator,external_id,molecule_id,source));
CREATE TABLE property_inputs(source INTEGER REFERENCES sources, payload_hash TEXT REFERENCES files, UNIQUE(source,payload_hash));
CREATE TABLE dataset_files(source INTEGER REFERENCES sources, member TEXT NOT NULL, file_hash TEXT REFERENCES files, UNIQUE(source,member));
