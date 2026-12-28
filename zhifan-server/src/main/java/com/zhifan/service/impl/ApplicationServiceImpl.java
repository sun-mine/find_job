package com.zhifan.service.impl;

import com.zhifan.dto.ApplicationRequest.*;
import com.zhifan.exception.BusinessException;
import com.zhifan.mapper.ApplicationMapper;
import com.zhifan.service.ApplicationService;
import java.util.Set;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import static com.zhifan.exception.BusinessException.require;
import static com.zhifan.exception.BusinessException.Code.*;

@Service
@Transactional
public class ApplicationServiceImpl implements ApplicationService {
    private static final Set<String> APPLIED = Set.of("applied", "interview", "exam", "offer", "rejected");
    private static final Set<String> READY = Set.of("saved", "ready");
    private final ApplicationMapper mapper;

    public ApplicationServiceImpl(ApplicationMapper mapper) { this.mapper = mapper; }

    @Override
    public void save(Save input) {
        long user = input.user();
        require(mapper.lockUser(user), NOT_FOUND);
        require(mapper.active(input.source(), input.job(), null), NOT_FOUND);
        if (mapper.findByJob(user, input.source(), input.job()) != null) return;
        mapper.insert(user, input.source(), input.job());
        String receipt = input.receipt();
        if (receipt != null && receipt.matches("[a-f0-9]{32}\\.(?:[1-9]|10)")) {
            mapper.markSeen(user, input.source(), input.job(), receipt.substring(0,32),
                Integer.parseInt(receipt.substring(33)));
        }
        mapper.action(user, mapper.findByJob(user, input.source(), input.job()), "saved");
    }

    private void freeze(long user, long track, String label, Long version) {
        String kind = "jd:" + track;
        if (mapper.archived(user, kind)) return;
        if (version == null && !label.isBlank() && !"当前简历".equals(label)) {
            var ids = mapper.matchingVersions(user, label);
            version = ids.size() == 1 ? ids.getFirst() : -1L;
        }
        require(mapper.archive(user, track, kind, label, version == null ? 0 : version) == 1, CONFLICT);
    }

    @Override
    public void change(Change input) {
        long user = input.user();
        require(mapper.lockUser(user), NOT_FOUND);
        var track = mapper.findById(user, input.id());
        require(track != null && track.revision() == input.revision(), CONFLICT);
        if (input.remove()) {
            mapper.remove(user, track.id());
            mapper.action(user, track, "removed");
        } else {
            String stage = input.stage();
            require(APPLIED.contains(stage) || READY.contains(stage) || "withdrawn".equals(stage), BAD_REQUEST);
            require(mapper.update(user, input.id(), input.revision(), stage, input.notes(), input.label(),
                input.applied(), input.next()) == 1, CONFLICT);
            if (APPLIED.contains(stage) || input.applied() != null) {
                if (!track.dated() && (READY.contains(track.stage()) || track.stage().equals("withdrawn")))
                    mapper.action(user, track, "applied");
                freeze(user, track.id(), input.label(), null);
            }
            if (!stage.equals(track.stage()) && Set.of("interview","offer","withdrawn").contains(stage))
                mapper.action(user, track, stage);
        }
    }

    @Override
    public boolean confirm(Confirmation input) {
        long user = input.user();
        require(input.confirmed() && input.version() >= 0, BAD_REQUEST);
        require(mapper.lockUser(user), NOT_FOUND);
        require(input.revision() == mapper.resumeRevision(user) && input.extra() == mapper.supplementId(user), CONFLICT);
        String label = input.version() == 0 ? "当前简历" : mapper.versionLabel(user, input.version())
            .orElseThrow(() -> new BusinessException(CONFLICT));
        require(mapper.active(input.source(), input.job(), input.company()), NOT_FOUND);
        var track = mapper.findByJob(user, input.source(), input.job());
        if (track == null) {
            mapper.insert(user, input.source(), input.job());
            track = mapper.findByJob(user, input.source(), input.job());
        }
        if (track.dated() || !READY.contains(track.stage())) return false;
        mapper.confirm(user, track.id(), label);
        mapper.action(user, track, "applied");
        freeze(user, track.id(), label, input.version());
        return true;
    }
}
