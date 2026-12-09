-- AURA tables for Azure SQL. Run once on an empty database (see docs/code-guide.md, "Azure SQL").
-- Made by aura_api.sql_store.schema("mssql"); change that function, not this file.

CREATE TABLE aura_state (id INT NOT NULL PRIMARY KEY, revision INT NOT NULL);
GO
CREATE TABLE aura_settings (name NVARCHAR(200) NOT NULL PRIMARY KEY, body NVARCHAR(MAX) NOT NULL);
GO
CREATE TABLE aura_cases (item_id NVARCHAR(200) NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body NVARCHAR(MAX) NOT NULL);
GO
CREATE TABLE aura_tools (item_id NVARCHAR(200) NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body NVARCHAR(MAX) NOT NULL);
GO
CREATE TABLE aura_files (item_id NVARCHAR(200) NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body NVARCHAR(MAX) NOT NULL);
GO
CREATE TABLE aura_people (item_id NVARCHAR(200) NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body NVARCHAR(MAX) NOT NULL, email NVARCHAR(200) NULL, entra_id NVARCHAR(200) NULL);
GO
CREATE TABLE aura_versions (item_id NVARCHAR(200) NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body NVARCHAR(MAX) NOT NULL);
GO
CREATE INDEX ix_aura_people_email ON aura_people (email);
GO
CREATE INDEX ix_aura_people_entra_id ON aura_people (entra_id);
GO
