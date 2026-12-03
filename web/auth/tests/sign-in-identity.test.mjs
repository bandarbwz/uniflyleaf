import assert from "node:assert/strict";
import test from "node:test";
import {signInEmail} from "../sign-in-identity.js";

test("City aliases change only the login identifier, never role, password, or recovery identity",()=>{
 assert.equal(signInEmail(" CTU1 ",true),"city-owner@uniflyleaf.com");
 assert.equal(signInEmail("CT International 01",true),"city-international01@uniflyleaf.com");
 assert.equal(signInEmail("ct-international-15",true),"city-international15@uniflyleaf.com");
 assert.equal(signInEmail("existing@example.test",true),"existing@example.test");
 assert.throws(()=>signInEmail("CTU1",false));
 assert.throws(()=>signInEmail("CT International 16",true));
 assert.throws(()=>signInEmail("CTU1@example.test@uniflyleaf.com",true));
});
