    table_name    |    column_name    |          data_type          
------------------+-------------------+-----------------------------
 alembic_version  | version_num       | character varying
 edges            | id                | uuid
 edges            | from_node         | uuid
 edges            | to_node           | uuid
 edges            | user_id           | uuid
 edges            | edge_type         | text
 edges            | match_strength    | double precision
 edges            | session_relation  | text
 edges            | explanation       | text
 edges            | created_at        | timestamp without time zone
 edges            | is_processed      | boolean
 feedback         | id                | uuid
 feedback         | user_id           | uuid
 feedback         | feedback_type     | character varying
 feedback         | subject           | character varying
 feedback         | message           | text
 feedback         | rating            | integer
 feedback         | contact_email     | character varying
 feedback         | status            | character varying
 feedback         | created_at        | timestamp without time zone
 feedback         | updated_at        | timestamp without time zone
 migration_errors | id                | uuid
 migration_errors | user_id           | uuid
 migration_errors | session_id        | uuid
 migration_errors | error_type        | character varying
 migration_errors | error_message     | text
 migration_errors | created_at        | timestamp without time zone
 nodes            | id                | uuid
 nodes            | user_id           | uuid
 nodes            | session_id        | uuid
 nodes            | text              | text
 nodes            | emotion           | text
 nodes            | theme             | text
 nodes            | cognition_type    | text
 nodes            | embedding         | bytea
 nodes            | created_at        | timestamp without time zone
 nodes            | is_processed      | boolean
 nodes            | is_encrypted      | boolean
 reflections      | id                | uuid
 reflections      | user_id           | uuid
 reflections      | generated_text    | text
 reflections      | generated_at      | timestamp without time zone
 reflections      | is_reflected      | boolean
 reflections      | confidence_score  | double precision
 reflections      | node_ids          | ARRAY
 reflections      | edge_ids          | ARRAY
 reflections      | feedback          | integer
 reflections      | is_viewed         | boolean
 reflections      | is_encrypted      | boolean
 refresh_tokens   | id                | integer
 refresh_tokens   | user_id           | uuid
 refresh_tokens   | token             | text
 refresh_tokens   | expires_at        | timestamp without time zone
 refresh_tokens   | issued_at         | timestamp without time zone
 refresh_tokens   | is_valid          | boolean
 refresh_tokens   | created_at        | timestamp without time zone
 sessions         | id                | uuid
 sessions         | user_id           | uuid
 sessions         | duration_seconds  | integer
 sessions         | raw_transcript    | text
 sessions         | created_at        | timestamp without time zone
 sessions         | is_processed      | boolean
 sessions         | is_encrypted      | boolean
 user_profiles    | user_id           | uuid
 user_profiles    | display_name      | text
 user_profiles    | birthdate         | date
 user_profiles    | gender            | text
 user_profiles    | language          | text
 user_profiles    | created_at        | timestamp without time zone
 user_profiles    | updated_at        | timestamp without time zone
 user_profiles    | profile_image_url | text
 user_profiles    | tour_completed    | boolean
 users            | id                | uuid
 users            | email             | character varying
 users            | created_at        | timestamp without time zone
 users            | password_hash     | character varying
 users            | updated_at        | timestamp without time zone
(77 rows)

