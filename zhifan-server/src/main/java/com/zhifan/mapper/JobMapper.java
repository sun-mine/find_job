package com.zhifan.mapper;

import com.zhifan.vo.JobSummary;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface JobMapper {
    @Select("""
        SELECT COUNT(*) AS total,
               COUNT(CASE WHEN closed_at IS NULL AND city_cn <> '' AND job_category = '技术' THEN 1 END) AS activeTechnical
        FROM recruitment_jobs
        """)
    JobSummary summary();
}
