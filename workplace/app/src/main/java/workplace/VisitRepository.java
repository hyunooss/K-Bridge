package workplace;

import java.sql.*;
import java.time.Instant;
import java.util.*;

/** Immutable self-recorded visit snapshots. All name/stamp writes lock the owner row. */
final class VisitRepository {
    private final SimpleAuthServer.JdbcUserRepository users;
    VisitRepository(SimpleAuthServer.JdbcUserRepository users){this.users=users;}
    void initializeSchema()throws SQLException {
        try(Connection c=users.connection();Statement s=c.createStatement()) {
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS category VARCHAR(30) NULL");
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS name VARCHAR(200) NULL");
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS name_en VARCHAR(200) NULL");
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS recorded_at DATETIME(6) NULL");
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS visit_sequence BIGINT UNSIGNED NOT NULL AUTO_INCREMENT UNIQUE");
            s.executeUpdate("ALTER TABLE stamps ADD COLUMN IF NOT EXISTS linked_legacy BOOLEAN NOT NULL DEFAULT FALSE");
            s.executeUpdate("CREATE TABLE IF NOT EXISTS stamp_sequence_allocations(id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB");
            s.executeUpdate("INSERT IGNORE INTO stamp_sequence_allocations(id) SELECT MAX(visit_sequence) FROM stamps HAVING MAX(visit_sequence) IS NOT NULL");
            s.executeUpdate("CREATE TABLE IF NOT EXISTS korean_names(user_id BIGINT UNSIGNED PRIMARY KEY,surname VARCHAR(10) NOT NULL,given_name VARCHAR(10) NOT NULL,started_at DATETIME(6) NOT NULL,start_sequence BIGINT UNSIGNED NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");
        }
    }
    private void lockOwner(Connection c,long owner)throws SQLException {
        try(PreparedStatement s=c.prepareStatement("SELECT id FROM users WHERE id=? FOR UPDATE")) {
            s.setLong(1,owner);try(ResultSet r=s.executeQuery()){if(!r.next())throw new SimpleAuthServer.ApiError(401,"unauthorized");}
        }
    }
    List<Map<String,Object>> stamps(long owner)throws SQLException {
        try(Connection c=users.connection()){return stamps(c,owner);}
    }
    private List<Map<String,Object>> stamps(Connection c,long owner)throws SQLException {
        List<Map<String,Object>> result=new ArrayList<>();
        try(PreparedStatement s=c.prepareStatement("SELECT place_id,category,name,name_en,created_at,recorded_at,visit_sequence,linked_legacy FROM stamps WHERE user_id=? ORDER BY visit_sequence ASC")) {
            s.setLong(1,owner);try(ResultSet r=s.executeQuery()){while(r.next())result.add(stamp(r));}
        }
        return result;
    }
    Map<String,Object> findStamp(long owner,String place)throws SQLException {
        try(Connection c=users.connection()){return findStamp(c,owner,place);}
    }
    private Map<String,Object> findStamp(Connection c,long owner,String place)throws SQLException {
        try(PreparedStatement s=c.prepareStatement("SELECT place_id,category,name,name_en,created_at,recorded_at,visit_sequence,linked_legacy FROM stamps WHERE user_id=? AND place_id=?")) {
            s.setLong(1,owner);s.setString(2,place);try(ResultSet r=s.executeQuery()){return r.next()?stamp(r):null;}
        }
    }
    private Map<String,Object> stamp(ResultSet r)throws SQLException {
        Map<String,Object> result=new LinkedHashMap<>();
        result.put("place_id",r.getString("place_id"));result.put("category",r.getString("category"));
        result.put("name",r.getString("name"));result.put("name_en",r.getString("name_en"));
        result.put("created_at",r.getTimestamp("created_at").toInstant().toString());
        Timestamp recorded=r.getTimestamp("recorded_at",Calendar.getInstance(TimeZone.getTimeZone("UTC")));result.put("recorded_at",recorded==null?null:recorded.toInstant().toString());
        result.put("visit_sequence",r.getLong("visit_sequence"));result.put("self_recorded",true);
        boolean linked=r.getBoolean("linked_legacy");result.put("linked_legacy",linked);result.put("linked_at",linked&&recorded!=null?recorded.toInstant().toString():null);
        return result;
    }
    private long nextSequence(Connection c)throws SQLException {
        // Honor legacy imports that used the original stamp AUTO_INCREMENT too.
        // This only advances the allocator; concurrent writers still obtain IDs
        // from MariaDB's atomic AUTO_INCREMENT instead of calculating MAX + 1.
        long highWatermark;
        try(Statement s=c.createStatement();ResultSet r=s.executeQuery("SELECT COALESCE(MAX(visit_sequence),0) FROM stamps")){r.next();highWatermark=r.getLong(1);}
        if(highWatermark>0)try(PreparedStatement s=c.prepareStatement("INSERT IGNORE INTO stamp_sequence_allocations(id) VALUES(?)")){s.setLong(1,highWatermark);s.executeUpdate();}
        try(PreparedStatement s=c.prepareStatement("INSERT INTO stamp_sequence_allocations VALUES()",Statement.RETURN_GENERATED_KEYS)) {
            s.executeUpdate();try(ResultSet r=s.getGeneratedKeys()){r.next();return r.getLong(1);}
        }
    }
    Map<String,Object> recordStamp(long owner,String place,Map<String,Object> metadata,boolean linkLegacy)throws Exception {
        try(Connection c=users.connection()) {
            c.setAutoCommit(false);
            try {
                lockOwner(c,owner);
                Map<String,Object> existing=findStamp(c,owner,place);
                if(existing!=null && (existing.get("category")!=null || !linkLegacy)){c.commit();return existing;}
                long sequence=nextSequence(c);
                if(existing==null)try(PreparedStatement s=c.prepareStatement("INSERT INTO stamps(user_id,place_id,category,name,name_en,recorded_at,visit_sequence) VALUES(?,?,?,?,?,UTC_TIMESTAMP(6),?)")) {
                    s.setLong(1,owner);s.setString(2,place);s.setString(3,(String)metadata.get("category"));s.setString(4,(String)metadata.get("name"));s.setString(5,(String)metadata.get("name_en"));s.setLong(6,sequence);s.executeUpdate();
                } else try(PreparedStatement s=c.prepareStatement("UPDATE stamps SET category=?,name=?,name_en=?,recorded_at=UTC_TIMESTAMP(6),visit_sequence=?,linked_legacy=TRUE WHERE user_id=? AND place_id=? AND category IS NULL")) {
                    s.setString(1,(String)metadata.get("category"));s.setString(2,(String)metadata.get("name"));s.setString(3,(String)metadata.get("name_en"));s.setLong(4,sequence);s.setLong(5,owner);s.setString(6,place);s.executeUpdate();
                }
                Map<String,Object> result=findStamp(c,owner,place);c.commit();return result;
            }catch(Exception e){c.rollback();throw e;}
        }
    }
    private KoreanNames.Choice choice(Connection c,long owner)throws SQLException {
        try(PreparedStatement s=c.prepareStatement("SELECT surname,given_name,started_at,start_sequence FROM korean_names WHERE user_id=?")) {
            s.setLong(1,owner);try(ResultSet r=s.executeQuery()){return r.next()?new KoreanNames.Choice(r.getString(1),r.getString(2),r.getTimestamp(3,Calendar.getInstance(TimeZone.getTimeZone("UTC"))).toInstant(),r.getLong(4)):null;}
        }
    }
    private List<KoreanNames.Visit> visits(List<Map<String,Object>> stamps) {
        List<KoreanNames.Visit> result=new ArrayList<>();
        for(Map<String,Object> stamp:stamps) {
            String at=(String)(stamp.get("recorded_at")==null?stamp.get("created_at"):stamp.get("recorded_at"));
            result.add(new KoreanNames.Visit((String)stamp.get("category"),((Number)stamp.get("visit_sequence")).longValue(),Instant.parse(at)));
        }
        return result;
    }
    Map<String,Object> name(long owner)throws Exception {
        try(Connection c=users.connection()) {
            c.setAutoCommit(false);
            try {
                lockOwner(c,owner);
                Map<String,Object> state=KoreanNames.state(choice(c,owner),visits(stamps(c,owner)));c.commit();return state;
            }catch(Exception e){c.rollback();throw e;}
        }
    }
    Map<String,Object> chooseName(long owner,String surname,String givenName)throws Exception {
        KoreanNames.validate(surname,givenName);
        try(Connection c=users.connection()) {
            c.setAutoCommit(false);
            try {
                lockOwner(c,owner);
                KoreanNames.Choice choice=choice(c,owner);
                List<Map<String,Object>> stamps=stamps(c,owner);
                Map<String,Object> state=KoreanNames.state(choice,visits(stamps));
                if(Boolean.TRUE.equals(state.get("locked"))) {
                    if(!choice.surname().equals(surname)||!choice.givenName().equals(givenName))throw new SimpleAuthServer.ApiError(409,"korean_name_locked");
                    c.commit();return state;
                }
                if(choice==null) {
                    long sequence=stamps.stream().mapToLong(x->((Number)x.get("visit_sequence")).longValue()).max().orElse(0L);
                    try(PreparedStatement s=c.prepareStatement("INSERT INTO korean_names(user_id,surname,given_name,started_at,start_sequence) VALUES(?,?,?,UTC_TIMESTAMP(6),?)")) {
                        s.setLong(1,owner);s.setString(2,surname);s.setString(3,givenName);s.setLong(4,sequence);s.executeUpdate();
                    }
                } else try(PreparedStatement s=c.prepareStatement("UPDATE korean_names SET surname=?,given_name=? WHERE user_id=?")) {
                    s.setString(1,surname);s.setString(2,givenName);s.setLong(3,owner);s.executeUpdate();
                }
                state=KoreanNames.state(choice(c,owner),visits(stamps));c.commit();return state;
            }catch(Exception e){c.rollback();throw e;}
        }
    }
}
