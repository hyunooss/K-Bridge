package workplace;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.sql.*;
import java.util.Base64;
import java.util.HexFormat;

/** Bounded work sessions. Only the refresh credential's SHA-256 is persisted. */
final class AuthSessionRepository {
    static final long ACCESS_SECONDS = 3600;
    static final long SESSION_SECONDS = 8 * 3600;
    private static final SecureRandom RANDOM = new SecureRandom();
    private final SimpleAuthServer.JdbcUserRepository users;

    AuthSessionRepository(SimpleAuthServer.JdbcUserRepository users) { this.users = users; }

    record Session(String id, long userId, long expiresAt, boolean revoked) {
        boolean active(long now) { return !revoked && expiresAt > now; }
        long accessExpiresAt(long now) { return Math.min(now + ACCESS_SECONDS, expiresAt); }
    }
    record Issued(Session session, String refreshToken) {}

    void initializeSchema() throws SQLException {
        try (Connection c=users.connection(); Statement s=c.createStatement()) {
            s.executeUpdate("CREATE TABLE IF NOT EXISTS auth_sessions (session_id CHAR(43) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY, user_id BIGINT UNSIGNED NOT NULL, refresh_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL, last_refresh_at BIGINT NOT NULL, revoked_at BIGINT NULL, INDEX sessions_user(user_id), FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");
        }
    }

    Issued create(long userId, long now) throws SQLException {
        String id=randomToken(), refresh=randomToken();
        long expires=now+SESSION_SECONDS;
        try(Connection c=users.connection(); PreparedStatement s=c.prepareStatement("INSERT INTO auth_sessions(session_id,user_id,refresh_hash,created_at,expires_at,last_refresh_at) VALUES(?,?,?,?,?,?)")) {
            s.setString(1,id);s.setLong(2,userId);s.setString(3,hash(refresh));s.setLong(4,now);s.setLong(5,expires);s.setLong(6,now);s.executeUpdate();
        }
        return new Issued(new Session(id,userId,expires,false),refresh);
    }

    Session byId(String id) throws SQLException {
        if(!validToken(id)) return null;
        return find("session_id",id);
    }

    Session byRefresh(String refresh) throws SQLException {
        if(!validToken(refresh)) return null;
        return find("refresh_hash",hash(refresh));
    }

    private Session find(String column,String value) throws SQLException {
        // Column is a private constant from the two methods above, never request input.
        try(Connection c=users.connection();PreparedStatement s=c.prepareStatement("SELECT session_id,user_id,expires_at,revoked_at FROM auth_sessions WHERE "+column+"=?")) {
            s.setString(1,value);
            try(ResultSet r=s.executeQuery()){return r.next()?new Session(r.getString(1),r.getLong(2),r.getLong(3),r.getObject(4)!=null):null;}
        }
    }

    void refreshed(String id,long now) throws SQLException {
        try(Connection c=users.connection();PreparedStatement s=c.prepareStatement("UPDATE auth_sessions SET last_refresh_at=? WHERE session_id=? AND revoked_at IS NULL AND expires_at>?")) {
            s.setLong(1,now);s.setString(2,id);s.setLong(3,now);
            if(s.executeUpdate()!=1) throw new SimpleAuthServer.ApiError(401,"session_expired_or_revoked");
        }
    }

    void revoke(String id,long now) throws SQLException {
        if(!validToken(id))return;
        try(Connection c=users.connection();PreparedStatement s=c.prepareStatement("UPDATE auth_sessions SET revoked_at=COALESCE(revoked_at,?) WHERE session_id=?")) {
            s.setLong(1,now);s.setString(2,id);s.executeUpdate();
        }
    }

    static boolean validToken(String token) {return token!=null && token.matches("[A-Za-z0-9_-]{43}");}
    static String randomToken() {byte[] bytes=new byte[32];RANDOM.nextBytes(bytes);return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);}
    static String hash(String value) {
        try {return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.US_ASCII)));}
        catch(java.security.NoSuchAlgorithmException impossible){throw new IllegalStateException("SHA-256 unavailable");}
    }
}
