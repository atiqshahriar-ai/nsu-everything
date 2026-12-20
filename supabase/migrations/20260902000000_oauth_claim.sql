-- Keep a consumed state's claim until the provider exchange commits. Disconnect
-- and a new authorization request can invalidate an exchange already in flight.
ALTER TABLE nsu.oauth_states ADD COLUMN claimed boolean NOT NULL DEFAULT false;
