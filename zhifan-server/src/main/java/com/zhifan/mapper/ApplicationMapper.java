package com.zhifan.mapper;

import com.zhifan.entity.Track;
import java.util.*;
import java.time.LocalDate;
import java.time.LocalDateTime;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class ApplicationMapper {
    private final JdbcTemplate db;

    public ApplicationMapper(JdbcTemplate db) { this.db = db; }

    public boolean lockUser(long user) {
        return !db.queryForList("SELECT id FROM users WHERE id=? FOR UPDATE", user).isEmpty();
    }

    public boolean active(String source, String job, String company) {
        return !db.queryForList("""
            SELECT 1 FROM recruitment_jobs WHERE source=? AND source_job_id=?
            AND closed_at IS NULL AND city_cn<>'' AND job_category='技术'
            AND (? IS NULL OR company=?) FOR SHARE
            """,source,job,company,company).isEmpty();
    }

    public Track findByJob(long user, String source, String job) {
        return lookup(user, "source=? AND source_job_id=?", source, job);
    }

    public Track findById(long user, long id) {
        return lookup(user, "id=?", id);
    }

    private Track lookup(long user, String condition, Object... parameters) {
        var args=new ArrayList<Object>();
        args.add(user);
        args.addAll(List.of(parameters));
        return db.query("SELECT * FROM job_tracks WHERE user_id=? AND "+condition+" FOR UPDATE",
            (rs,i)->new Track(rs.getLong("id"),rs.getString("source"),rs.getString("source_job_id"),
                rs.getString("stage"),rs.getDate("applied_on")!=null,rs.getLong("revision")),
            args.toArray()).stream().findFirst().orElse(null);
    }

    public void action(long user,Track track,String name) {
        db.update("""
            INSERT INTO rec_actions(user_id,source,source_job_id,action,request_id)
            VALUES(?,?,?,?,(SELECT request_id FROM rec_results WHERE user_id=? AND source=? AND source_job_id=?
                AND seen_at>=NOW(6)-INTERVAL 7 DAY ORDER BY seen_at DESC LIMIT 1))
            """,user,track.source(),track.job(),name,user,track.source(),track.job());
    }

    public void insert(long user,String source,String job) {
        db.update("INSERT INTO job_tracks(user_id,source,source_job_id,notes) VALUES(?,?,?,'')",user,source,job);
    }

    public void markSeen(long user,String source,String job,String requestId,int position) {
        db.update("""
            UPDATE rec_results SET seen_at=COALESCE(seen_at,NOW(6))
            WHERE user_id=? AND source=? AND source_job_id=? AND request_id=? AND pos=?
              AND sent_at>=NOW()-INTERVAL 24 HOUR
            """,user,source,job,requestId,position);
    }

    public boolean archived(long user, String kind) {
        return !db.queryForList("SELECT id FROM career_records WHERE user_id=? AND kind=?",user,kind).isEmpty();
    }

    public List<Long> matchingVersions(long user,String label) {
        return db.queryForList("""
            SELECT id FROM career_records WHERE user_id=? AND kind='version' AND BINARY label=BINARY ?
            """,Long.class,user,label);
    }

    public int archive(long user,long track,String kind,String label,long selected) {
        return db.update("""
            INSERT INTO career_records(user_id,kind,label,payload)
            SELECT t.user_id,?,?,JSON_OBJECT(
                'job', JSON_OBJECT('id',t.id,'source',j.source,'source_job_id',j.source_job_id,
                    'company',j.company,'title',j.title,'city',j.city_cn,'requirements',j.requirements,
                    'responsibilities',j.responsibilities,'apply_url',j.apply_url,'closed_at',j.closed_at),
                'version_id',?,'revision',IF(?=0,COALESCE(r.version,0),NULL),
                'resume', JSON_REMOVE(COALESCE(IF(?=0,r.profile,v.payload),JSON_OBJECT()),'$.attachment'))
            FROM job_tracks t JOIN recruitment_jobs j USING(source,source_job_id)
            LEFT JOIN user_resumes r ON r.user_id=t.user_id
            LEFT JOIN career_records v ON v.id=? AND v.user_id=t.user_id AND v.kind='version'
            WHERE t.id=? AND t.user_id=?
            """,kind,label.isBlank()?"当前简历":label,selected,selected,selected,selected,track,user);
    }

    public void remove(long user,long id) {
        db.update("DELETE FROM job_tracks WHERE id=? AND user_id=?",id,user);
        db.update("DELETE FROM career_records WHERE user_id=? AND kind=?",user,"jd:"+id);
    }

    public int update(long user, long id, long revision, String stage, String notes, String label,
                      LocalDate applied, LocalDateTime next) {
        return db.update("""
            UPDATE job_tracks SET stage=?,notes=?,resume_label=?,applied_on=?,next_at=?,revision=revision+1
            WHERE user_id=? AND id=? AND revision=?
            """,stage,notes,label,applied,next,user,id,revision);
    }

    public long resumeRevision(long user) {
        return db.queryForObject("SELECT COALESCE(MAX(version),0) FROM user_resumes WHERE user_id=?",Long.class,user);
    }

    public long supplementId(long user) {
        return db.queryForObject("SELECT COALESCE(MAX(id),0) FROM career_records WHERE user_id=? AND kind='autofill'",Long.class,user);
    }

    public Optional<String> versionLabel(long user,long version) {
        return db.queryForList("SELECT label FROM career_records WHERE user_id=? AND id=? AND kind='version'",
            String.class,user,version).stream().findFirst();
    }

    public void confirm(long user,long id,String label) {
        db.update("""
            UPDATE job_tracks SET stage='applied',applied_on=CURRENT_DATE,resume_label=LEFT(?,100),
            revision=revision+1 WHERE user_id=? AND id=?
            """,label,user,id);
    }
}
