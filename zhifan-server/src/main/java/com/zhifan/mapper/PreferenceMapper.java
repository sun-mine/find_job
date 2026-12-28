package com.zhifan.mapper;

import org.apache.ibatis.annotations.*;

@Mapper
public interface PreferenceMapper {
    @Insert("""
        INSERT INTO career_preferences(user_id,settings) VALUES(#{uid},#{body})
        ON DUPLICATE KEY UPDATE settings=#{body}
        """)
    void save(@Param("uid") long uid, @Param("body") String body);
}
